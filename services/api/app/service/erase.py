"""Per-user erase: every stored version of a user's outputs and manifest, with an audit record.

Order: refuse while a job targets the user -> take the user's manifest lock ->
list every version and delete marker under outputs/recent/<user>/,
outputs/archive/<user>/ and the exact manifest key. A dry run returns that list
and deletes nothing. Applying batch-deletes by VersionId, lists again, and
writes `flux/audit/erase/<date>/<erase_id>.json` with `remaining_versions`.
Anything left over makes the status `incomplete` (HTTP 500 with the audit key).

The audit record holds ids, timestamps, counts and the deleted keys with their
version ids; never prompts or image bytes. `flux/audit/` is never in scope.
"""

import logging
import secrets
import threading
from collections.abc import Callable
from datetime import datetime

from app.config import layout
from app.repo.audit_store import AuditStore
from app.repo.manifest_store import ManifestStore
from app.repo.output_store import ObjectVersion, OutputStore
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
        token: Callable[[], str] = lambda: secrets.token_hex(6),
    ):
        self.store = store
        self.manifests = manifests
        self.audit = audit
        self.clock = clock
        self.busy_users = busy_users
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
                versions = self.scope_versions(user)
                refs = [_ref(v) for v in versions]
                if dry_run:
                    return EraseResult(
                        erase_id=erase_id, user=user, dry_run=True, versions=refs,
                        version_count=len(refs), manifest_key=manifest, status="planned",
                    )
                try:
                    self.store.delete_versions(versions)
                except RuntimeError:
                    # B2 refused part of the batch. Never stop here: re-list and
                    # audit what is left, so a partial erase is recorded as one.
                    logger.error("Erase %s: batch delete failed", erase_id, exc_info=True)
                remaining = len(self.scope_versions(user))
        finally:
            with self._guard:
                self._erasing.discard(user)

        status = "completed" if remaining == 0 else "incomplete"
        audit_key = layout.erase_audit_key(erase_id, requested_at)
        self.audit.write(
            EraseAuditRecord(
                erase_id=erase_id, user=user, requested_at=requested_at,
                completed_at=self.clock(), version_count=len(refs),
                object_count=len({r.key for r in refs}), remaining_versions=remaining,
                status=status, audit_key=audit_key, deleted=refs,
            )
        )
        logger.info("Erase %s: user=%s versions=%d remaining=%d", erase_id, user, len(refs),
                    remaining)
        if remaining:
            raise EraseIncompleteError(
                f"Erase of {user} left {remaining} versions; see audit record {audit_key}",
                audit_key,
            )
        return EraseResult(
            erase_id=erase_id, user=user, dry_run=False, versions=refs,
            version_count=len(refs), manifest_key=manifest, audit_key=audit_key,
            remaining_versions=0, status="completed",
        )

    def audit_records(self, user: str | None = None) -> list[EraseAuditRecord]:
        if user is not None:
            check_user(user)
        return self.audit.list(user)
