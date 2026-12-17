"""The bucket explorer refuses to delete outputs, manifests and audit records (409)."""

import pytest

from app.service import files as files_service


@pytest.mark.parametrize(
    "key",
    [
        "flux/outputs/recent/alice/2026-03-15/20260315T120000Z-00000001.png",
        "flux/outputs/archive/alice/2026-03/20260315T120000Z-00000001.json",
        "flux/manifests/alice.jsonl",
        "flux/audit/erase/2026-03-15/e1.json",
    ],
)
async def test_protected_keys_return_409(client, monkeypatch, key):
    deleted: list[str] = []
    monkeypatch.setattr(files_service, "delete_file", deleted.append)
    by_path = await client.delete(f"/files/{key}")
    by_query = await client.delete("/files-by-key", params={"key": key})
    assert by_path.status_code == 409 and by_query.status_code == 409
    assert deleted == []


async def test_other_keys_still_delete(client, monkeypatch):
    deleted: list[str] = []
    monkeypatch.setattr(files_service, "delete_file", deleted.append)
    r = await client.delete("/files/flux/notes.txt")
    assert r.status_code == 200
    assert deleted == ["flux/notes.txt"]
