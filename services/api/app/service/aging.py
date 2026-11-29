"""Age job: move outputs older than N days from outputs/recent/ to outputs/archive/.

Per image the order is copy -> verify -> rewrite manifest -> delete recent:
  1. server-side copy of the PNG and its sidecar (metadata preserved),
  2. head the archive copies and check the PNG's size and `sha256` metadata,
  3. point the manifest line at the archive keys,
  4. only then delete every version of the recent keys.
A crash at any step leaves the image readable at the key its manifest names.
The worst case is a recent copy no manifest line references (an orphan), which
the next applied run finds and removes. Re-running is idempotent.

Age is measured from the manifest's `created_at`, never from LastModified,
because a copy resets LastModified. `as_of` overrides the clock so a future
date can preview (or test) aging.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from app.config import layout
from app.repo.manifest_store import ManifestStore
from app.repo.output_store import OutputStore
from app.service.errors import InvalidRequestError
from app.service.images import check_user, utcnow
from app.types.images import ImageRecord
from app.types.lifecycle import AgeJobResult, ArchiveMove

logger = logging.getLogger(__name__)

# A recent object younger than this is never treated as an orphan: a batch
# writes its PNGs before its manifest line, so a brand-new object can be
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
    ):
        self.store = store
        self.manifests = manifests
        self.default_days = default_days
        self.clock = clock
        self.busy_users = busy_users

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
        cutoff = now - timedelta(days=days)
        users = [user] if user else self.manifests.list_users()
        moves: list[ArchiveMove] = []
        kept = 0
        orphans = 0
        for name in users:
            records = self.manifests.read(name)
            recent = [r for r in records if r.tier == "recent"]
            due = [r for r in recent if _aware(r.created_at) <= cutoff]
            kept += len(recent) - len(due)
            for record in due:
                to_png, _ = layout.archive_keys(name, record.image_id, record.created_at)
                moves.append(
                    ArchiveMove(
                        user=name, image_id=record.image_id, from_key=record.output_key,
                        to_key=to_png, created_at=record.created_at,
                    )
                )
                if not dry_run:
                    self._move(record)
            if not dry_run:
                orphans += self._remove_orphans(name)
        logger.info(
            "Age job: users=%d moved=%d kept=%d orphans=%d dry_run=%s",
            len(users), len(moves), kept, orphans, dry_run,
        )
        return AgeJobResult(
            as_of=now, cutoff=cutoff, older_than_days=days, dry_run=dry_run,
            moves=moves, kept_count=kept, orphans_removed=orphans,
        )

    def _move(self, record: ImageRecord) -> None:
        to_png, to_json = layout.archive_keys(record.user, record.image_id, record.created_at)
        self.store.copy(record.output_key, to_png)
        head = self.store.head(to_png)
        if head is None or head.size != record.size_bytes or (
            head.metadata.get("sha256") != record.sha256
        ):
            raise RuntimeError(
                f"Archive copy of {record.image_id} failed verification; recent copy kept"
            )
        self.store.copy(record.metadata_key, to_json)
        if self.store.head(to_json) is None:
            raise RuntimeError(f"Sidecar copy of {record.image_id} missing; recent copy kept")
        archived = record.model_copy(
            update={
                "output_key": to_png,
                "metadata_key": to_json,
                "tier": "archive",
                "archived_at": self.clock(),
            }
        )
        self.manifests.update(
            record.user,
            lambda rs: [archived if r.image_id == record.image_id else r for r in rs],
        )
        for key in (record.output_key, record.metadata_key):
            self.store.delete_versions(self.store.key_versions(key))

    def _remove_orphans(self, user: str) -> int:
        """Delete recent objects no manifest line references (left by a crashed move)."""
        if user in self.busy_users():
            return 0
        referenced = {
            key
            for r in self.manifests.read(user)
            for key in (r.output_key, r.metadata_key)
        }
        grace_start = self.clock() - ORPHAN_GRACE
        orphan_keys = {
            o.key
            for o in self.store.list(layout.user_recent_prefix(user))
            if o.key not in referenced and _aware(o.last_modified) <= grace_start
        }
        for key in sorted(orphan_keys):
            logger.info("Removing orphan %s", key)
            self.store.delete_versions(self.store.key_versions(key))
        return len(orphan_keys)
