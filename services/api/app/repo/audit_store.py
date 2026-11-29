"""Erase audit records at `flux/audit/erase/<YYYY-MM-DD>/<erase_id>.json`.

Append-only: records are written once and never rewritten or deleted by the
app (the bucket explorer refuses to delete them, and no erase scope covers
`flux/audit/`).
"""

import json

from app.config.layout import ERASE_AUDIT_PREFIX
from app.repo.output_store import OutputStore
from app.types.lifecycle import EraseAuditRecord


class AuditStore:
    def __init__(self, store: OutputStore):
        self._store = store

    def write(self, record: EraseAuditRecord) -> None:
        body = json.dumps(record.model_dump(mode="json"), indent=2).encode("utf-8")
        self._store.put(record.audit_key, body, "application/json")

    def list(self, user: str | None = None) -> list[EraseAuditRecord]:
        out: list[EraseAuditRecord] = []
        for obj in self._store.list(ERASE_AUDIT_PREFIX):
            if not obj.key.endswith(".json"):
                continue
            data = self._store.get(obj.key)
            if data is None:
                continue
            record = EraseAuditRecord.model_validate(json.loads(data))
            if user is None or record.user == user:
                out.append(record)
        out.sort(key=lambda r: r.requested_at, reverse=True)
        return out
