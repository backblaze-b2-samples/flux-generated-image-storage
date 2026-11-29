"""Per-user JSONL manifests at `flux/manifests/<user>.jsonl`.

B2 has no append, so every change is a read-modify-write of the whole file.
That is safe because the API process is the single writer: each user has its
own `threading.RLock`, and every mutation goes through `update()` under it.

The same per-user lock is the exclusion between erase, single-image delete and
the age job's moves (`locked()`). It is reentrant so a holder can still call
`update()`; take it only while holding no other app lock, which keeps one lock
order everywhere.
Running a second API process (or the CLI against a live API) for the same user
could lose an update; see docs/RELIABILITY.md.

Each rewrite adds a version in B2, and the old version still holds the old
prompts. After a successful write, pruning attempts to delete every superseded
version. Prune failures are logged without failing the committed update; old
versions remain until a later successful prune or user erase.
"""

import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from app.config.layout import MANIFEST_PREFIX, manifest_key, user_from_manifest_key
from app.repo.output_store import OutputStore
from app.types.images import ImageRecord

logger = logging.getLogger(__name__)

_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


def _lock_for(user: str) -> threading.RLock:
    with _locks_guard:
        return _locks.setdefault(user, threading.RLock())


def encode_lines(records: list[ImageRecord]) -> bytes:
    return "".join(r.model_dump_json() + "\n" for r in records).encode("utf-8")


def decode_lines(data: bytes) -> list[ImageRecord]:
    return [
        ImageRecord.model_validate(json.loads(line))
        for line in data.decode("utf-8").splitlines()
        if line.strip()
    ]


class ManifestStore:
    def __init__(self, store: OutputStore):
        self._store = store

    @contextmanager
    def locked(self, user: str) -> Iterator[None]:
        """Hold the user's lock: excludes manifest writes, erase, delete and age moves."""
        with _lock_for(user):
            yield

    def read(self, user: str) -> list[ImageRecord]:
        data = self._store.get(manifest_key(user))
        return decode_lines(data) if data else []

    def update(
        self, user: str, change: Callable[[list[ImageRecord]], list[ImageRecord]]
    ) -> list[ImageRecord]:
        """Apply `change` to the current lines and write the result, atomically per user."""
        with _lock_for(user):
            records = change(self.read(user))
            key = manifest_key(user)
            if records:
                self._store.put(key, encode_lines(records), "application/x-ndjson")
                try:
                    self.prune(user)
                except Exception:
                    # The manifest is committed; callers must not roll back its objects.
                    logger.warning("Manifest pruning failed for %s", key, exc_info=True)
            else:
                self._store.delete_versions(self._store.key_versions(key))
            return records

    def prune(self, user: str) -> int:
        """Delete every version of the manifest except the latest one."""
        stale = [v for v in self._store.key_versions(manifest_key(user)) if not v.is_latest]
        return len(self._store.delete_versions(stale)) if stale else 0

    def append_many(self, user: str, records: list[ImageRecord]) -> None:
        self.update(user, lambda rs: [*rs, *records])

    def remove(self, user: str, image_id: str) -> None:
        self.update(user, lambda rs: [r for r in rs if r.image_id != image_id])

    def list_users(self) -> list[str]:
        names = (user_from_manifest_key(o.key) for o in self._store.list(MANIFEST_PREFIX))
        return sorted(n for n in names if n)
