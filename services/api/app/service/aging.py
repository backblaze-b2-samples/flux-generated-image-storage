"""Age job: move outputs older than N days from outputs/recent/ to outputs/archive/.

Per image the order is copy -> verify -> rewrite manifest -> delete recent:
  1. server-side copy of the PNG and its sidecar (metadata preserved),
  2. head the archive copies and check the PNG's size and `sha256` metadata,
  3. point the manifest line at the archive keys,
  4. only then delete every version of the recent keys.
A crash at any step leaves the image readable at the key its manifest names.
A failed image is reported in `failures` and the run continues with the rest.

Each user is processed under the user's lock (`ManifestStore.locked`), the same
exclusion erase and single-image delete hold, and the manifest is read inside
it, so no move works from a stale snapshot. A user being erased is skipped.

Each run then sweeps the user's recent and archive prefixes: objects no
manifest line references (a crashed or failed move), older than a grace window,
are removed with every version, and noncurrent versions under referenced
archive keys (a re-copy) are pruned. A dry run lists the same candidates and
deletes nothing. An all-users run also finds users from the output prefixes, so
the outputs of a user whose manifest is gone are swept too. Re-running is
idempotent.

Age is measured from the manifest's `created_at`, never from LastModified,
because a copy resets LastModified. `as_of` overrides the clock.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from app.config import layout
from app.repo.manifest_store import ManifestStore
from app.repo.output_store import OutputStore
from app.service.errors import InvalidRequestError
from app.service.images import check_user, utcnow
from app.types.images import ImageRecord
from app.types.lifecycle import (
    AgeFailure,
    AgeJobResult,
    AgeProgress,
    ArchiveMove,
    ObjectVersionRef,
)

logger = logging.getLogger(__name__)

# A batch writes its PNGs before its manifest line, so a brand-new object can be
# unreferenced for a moment while the job that wrote it is still saving.
ORPHAN_GRACE = timedelta(minutes=10)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class AgingService:
    def __init__(
        self,
        store: OutputStore,
        manifests: ManifestStore,
        default_days: int,
        clock: Callable[[], datetime] = utcnow,
        busy_users: Callable[[], set[str]] = set,
        is_erasing: Callable[[str], bool] = lambda _user: False,
    ):
        self.store = store
        self.manifests = manifests
        self.default_days = default_days
        self.clock = clock
        self.busy_users = busy_users
        self.is_erasing = is_erasing
        self._progress = AgeProgress()
        self._progress_lock = threading.Lock()

    def progress(self) -> AgeProgress:
        """The latest run's counts so far: a real run takes seconds per image."""
        with self._progress_lock:
            return self._progress

    def _report(self, **changes) -> None:
        with self._progress_lock:
            update = {k: getattr(self._progress, k) + v if k in ("due", "moved", "failed")
                      else v for k, v in changes.items()}
            self._progress = self._progress.model_copy(update=update)

    def age(
        self,
        user: str | None = None,
        older_than_days: int | None = None,
        as_of: datetime | None = None,
        dry_run: bool = True,
    ) -> AgeJobResult:
        if user is not None:
            check_user(user)
        days = self.default_days if older_than_days is None else older_than_days
        if days < 0:
            raise InvalidRequestError("older_than_days must be >= 0")
        now = _aware(as_of) if as_of else self.clock()
        result = AgeJobResult(
            as_of=now, cutoff=now - timedelta(days=days), older_than_days=days,
            dry_run=dry_run, moves=[], kept_count=0, orphans_removed=0,
        )
        with self._progress_lock:
            self._progress = AgeProgress(running=True, dry_run=dry_run, started_at=self.clock())
        try:
            for name in [user] if user else self._all_users():
                with self.manifests.locked(name):
                    if self.is_erasing(name):
                        result.skipped_users.append(name)
                        continue
                    self._report(current_user=name)
                    self._age_user(name, result)
        finally:
            self._report(running=False, current_user=None, finished_at=self.clock())
        logger.info(
            "Age job: moved=%d kept=%d failed=%d skipped=%d orphans=%d dry_run=%s",
            len(result.moves), result.kept_count, len(result.failures),
            len(result.skipped_users), result.orphans_removed, dry_run,
        )
        return result

    def _all_users(self) -> list[str]:
        names = set(self.manifests.list_users())
        for prefix in (layout.RECENT_PREFIX, layout.ARCHIVE_PREFIX):
            names.update(n for o in self.store.list(prefix) if (n := layout.user_from_output_key(o.key)))
        return sorted(names)

    def _age_user(self, user: str, result: AgeJobResult) -> None:
        recent = [r for r in self.manifests.read(user) if r.tier == "recent"]
        due = [r for r in recent if _aware(r.created_at) <= result.cutoff]
        result.kept_count += len(recent) - len(due)
        self._report(due=len(due))
        for record in due:
            to_png, _ = layout.archive_keys(user, record.image_id, record.created_at)
            move = ArchiveMove(
                user=user, image_id=record.image_id, from_key=record.output_key,
                to_key=to_png, created_at=record.created_at,
            )
            if result.dry_run:
                result.moves.append(move)
                self._report(moved=1)
                continue
            try:
                if self._move(record):
                    result.moves.append(move)
                    self._report(moved=1)
            except RuntimeError as e:
                self._report(failed=1)
                logger.error("Age move failed for %s/%s", user, record.image_id, exc_info=True)
                result.failures.append(
                    AgeFailure(user=user, image_id=record.image_id, error=str(e))
                )
        self._sweep(user, result)

    def _move(self, record: ImageRecord) -> bool:
        """Move one image. False when its manifest line vanished during the copy."""
        to_png, to_json = layout.archive_keys(record.user, record.image_id, record.created_at)
        self.store.copy(record.output_key, to_png)
        head = self.store.head(to_png)
        if head is None or head.size != record.size_bytes or (
            head.metadata.get("sha256") != record.sha256
        ):
            raise RuntimeError(
                f"Archive copy of {record.image_id} failed verification; recent copy kept"
            )
        source_sidecar = self.store.head(record.metadata_key)
        self.store.copy(record.metadata_key, to_json)
        copied_sidecar = self.store.head(to_json)
        if source_sidecar is None or copied_sidecar is None or (
            copied_sidecar.size != source_sidecar.size
        ):
            raise RuntimeError(
                f"Sidecar copy of {record.image_id} failed verification; recent copy kept"
            )
        archived = record.model_copy(
            update={
                "output_key": to_png, "metadata_key": to_json,
                "tier": "archive", "archived_at": self.clock(),
            }
        )
        found = False

        def swap(records: list[ImageRecord]) -> list[ImageRecord]:
            nonlocal found
            found = any(r.image_id == record.image_id for r in records)
            return [archived if r.image_id == record.image_id else r for r in records]

        self.manifests.update(record.user, swap)
        if not found:
            # Deleted while it was being copied: the copies must not outlive it.
            for key in (to_png, to_json):
                self.store.delete_versions(self.store.key_versions(key))
            return False
        for key in (record.output_key, record.metadata_key):
            self.store.delete_versions(self.store.key_versions(key))
        return True

    def _sweep(self, user: str, result: AgeJobResult) -> None:
        """Remove (or, on a dry run, list) unreferenced objects and stale archive versions."""
        if user in self.busy_users():
            return
        referenced = {
            key for r in self.manifests.read(user) for key in (r.output_key, r.metadata_key)
        }
        grace_start = self.clock() - ORPHAN_GRACE
        for prefix in (layout.user_recent_prefix(user), layout.user_archive_prefix(user)):
            versions = self.store.list_versions(prefix)
            newest: dict[str, datetime] = {}
            for v in versions:
                if v.last_modified is not None:
                    seen = newest.get(v.key)
                    stamp = _aware(v.last_modified)
                    newest[v.key] = max(seen, stamp) if seen else stamp
            orphans = {
                key for key, stamp in newest.items()
                if key not in referenced and stamp <= grace_start
            }
            stale = [
                v for v in versions
                if v.key in referenced and not v.is_latest
                and v.key.startswith(layout.ARCHIVE_PREFIX)
            ]
            result.orphan_keys.extend(sorted(orphans))
            result.stale_versions.extend(
                ObjectVersionRef(key=v.key, version_id=v.version_id,
                                 is_delete_marker=v.is_delete_marker)
                for v in stale
            )
            doomed = [v for v in versions if v.key in orphans] + stale
            if result.dry_run or not doomed:
                continue
            logger.info("Sweep %s: %d orphan keys, %d stale versions", prefix,
                        len(orphans), len(stale))
            self.store.delete_versions(doomed)
            result.orphans_removed += len(orphans)
            result.stale_versions_pruned += len(stale)
