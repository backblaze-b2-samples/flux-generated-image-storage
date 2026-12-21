"""Per-user erase: every stored version of a user's outputs and manifest, with an audit record.

Order: refuse while a job targets the user -> take the user's manifest lock ->
list every version and delete marker under outputs/recent/<user>/,
outputs/archive/<user>/ and the exact manifest key. A dry run returns that list
and deletes nothing. Applying batch-deletes by VersionId, lists again, and
writes `flux/audit/erase/<date>/<erase_id>.json`.

Once any delete was attempted the audit record is always written, whatever
failed: B2 refusing part of a batch, a transport error mid-batch, or the
re-list itself. Anything left over (or a re-list that could not run) makes the
status `incomplete`, and the API answers 500 naming the audit key. If even the
audit write fails, a structured error log carries the erase id and the plan.

The audit record holds ids, timestamps, counts, the versions B2 confirmed as
deleted and any that remain; never prompts or image bytes. `flux/audit/` is
never in scope.
"""

import logging
import secrets
import threading
from collections.abc import Callable
from datetime import datetime

from app.config import layout
from app.repo.audit_store import AuditStore
from app.repo.manifest_store import ManifestStore
from app.repo.output_store import BatchDeleteError, ObjectVersion, OutputStore
from app.service.errors import ConflictError, EraseIncompleteError
from app.service.images import check_user, utcnow
from app.types.lifecycle import EraseAuditRecord, EraseResult, ObjectVersionRef

logger = logging.getLogger(__name__)


def _ref(v: ObjectVersion) -> ObjectVersionRef:
    return ObjectVersionRef(key=v.key, version_id=v.version_id, is_delete_marker=v.is_delete_marker)


class EraseService:
    def __init__(
        self,
        store: OutputStore,
        manifests: ManifestStore,
        audit: AuditStore,
        clock: Callable[[], datetime] = utcnow,
        busy_users: Callable[[], set[str]] = set,
        *,
        clear_completed_jobs: Callable[[str], None],
        token: Callable[[], str] = lambda: secrets.token_hex(6),
    ):
        self.store = store
        self.manifests = manifests
        self.audit = audit
        self.clock = clock
        self.busy_users = busy_users
        self.clear_completed_jobs = clear_completed_jobs
        self._token = token
        self._erasing: set[str] = set()
        self._guard = threading.Lock()

    def is_erasing(self, user: str) -> bool:
        with self._guard:
            return user in self._erasing

    def admit_generation[T](self, user: str, enqueue: Callable[[], T]) -> T:
        """Run `enqueue` (which must make `user` busy) unless an erase of `user` runs.

        Holds the same guard as the erase's busy check, so the two never interleave.
        """
        with self._guard:
            if user in self._erasing:
                raise ConflictError(f"User {user} is being erased; try again afterwards.")
            return enqueue()

    def scope_versions(self, user: str) -> list[ObjectVersion]:
        prefixes, manifest = layout.erase_scope(user)
        found = [v for p in prefixes for v in self.store.list_versions(p)]
        return found + self.store.key_versions(manifest)

    def erase(self, user: str, dry_run: bool = True) -> EraseResult:
        check_user(user)
        requested_at = self.clock()
        erase_id = f"{requested_at.strftime('%Y%m%dT%H%M%SZ')}-{self._token()}"
        manifest = layout.manifest_key(user)
        # The busy check and the "erasing" mark are one atomic step under the
        # guard that `admit_generation()` also holds while it enqueues, so a
        # generation request either queues first (and the erase is refused) or
        # sees the mark and is refused; it can never slip in between.
        with self._guard:
            if user in self.busy_users():
                raise ConflictError(
                    f"User {user} has a queued or running generation job; erase after it finishes."
                )
            if user in self._erasing:
                raise ConflictError(f"An erase of user {user} is already running.")
            self._erasing.add(user)
        try:
            with self.manifests.locked(user):
                planned = [_ref(v) for v in self.scope_versions(user)]
                if dry_run:
                    return EraseResult(
                        erase_id=erase_id, user=user, dry_run=True, versions=planned,
                        version_count=len(planned), manifest_key=manifest, status="planned",
                    )
                confirmed, remaining = self._delete_and_relist(user, erase_id, planned)
            result = self._finish(user, erase_id, requested_at, planned, confirmed, remaining)
            with self._guard:
                self.clear_completed_jobs(user)
            return result
        finally:
            with self._guard:
                self._erasing.discard(user)

    def _delete_and_relist(
        self, user: str, erase_id: str, planned: list[ObjectVersionRef]
    ) -> tuple[set[tuple[str, str]], list[ObjectVersionRef] | None]:
        """Delete the plan, then re-list. Never raises: failures become audit data."""
        targets = [
            ObjectVersion(r.key, r.version_id, r.is_delete_marker, False, None) for r in planned
        ]
        try:
            confirmed = set(self.store.delete_versions(targets))
        except BatchDeleteError as e:
            logger.error("Erase %s: %s", erase_id, e)
            confirmed = set(e.deleted)
        except Exception:
            logger.error("Erase %s: batch delete failed", erase_id, exc_info=True)
            confirmed = set()
        try:
            remaining = [_ref(v) for v in self.scope_versions(user)]
        except Exception:
            logger.error("Erase %s: re-list failed; remaining unknown", erase_id, exc_info=True)
            remaining = None
        return confirmed, remaining

    def _finish(
        self,
        user: str,
        erase_id: str,
        requested_at: datetime,
        planned: list[ObjectVersionRef],
        confirmed: set[tuple[str, str]],
        remaining: list[ObjectVersionRef] | None,
    ) -> EraseResult:
        deleted = [r for r in planned if (r.key, r.version_id) in confirmed]
        left = None if remaining is None else len(remaining)
        status = "completed" if left == 0 else "incomplete"
        audit_key = layout.erase_audit_key(erase_id, requested_at)
        record = EraseAuditRecord(
            erase_id=erase_id, user=user, requested_at=requested_at,
            completed_at=self.clock(), version_count=len(planned),
            object_count=len({r.key for r in deleted}), remaining_versions=left,
            status=status, audit_key=audit_key, deleted=deleted, remaining=remaining or [],
        )
        try:
            self.audit.write(record)
        except Exception:
            logger.error(
                "Erase %s: AUDIT WRITE FAILED user=%s planned=%s confirmed=%d remaining=%s",
                erase_id, user,
                [f"{r.key}@{r.version_id}" for r in planned], len(deleted), left,
                exc_info=True,
            )
            raise EraseIncompleteError(
                f"Erase {erase_id} of {user} ran, but its audit record could not be written "
                f"to {audit_key}; see the API log",
                audit_key,
            ) from None
        logger.info("Erase %s: user=%s planned=%d deleted=%d remaining=%s", erase_id, user,
                    len(planned), len(deleted), left)
        if status != "completed":
            what = "an unknown number of" if left is None else str(left)
            raise EraseIncompleteError(
                f"Erase of {user} left {what} versions; see audit record {audit_key}", audit_key
            )
        return EraseResult(
            erase_id=erase_id, user=user, dry_run=False, versions=planned,
            version_count=len(planned), manifest_key=layout.manifest_key(user),
            audit_key=audit_key, remaining_versions=0, status="completed",
        )

    def audit_records(self, user: str | None = None) -> list[EraseAuditRecord]:
        if user is not None:
            check_user(user)
        return self.audit.list(user)
