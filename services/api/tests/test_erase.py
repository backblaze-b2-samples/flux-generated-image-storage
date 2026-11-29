"""Per-user erase: dry run vs apply, isolation, busy refusal, audit contents."""

import json
import threading
from datetime import timedelta

import pytest

from app.service.errors import ConflictError, EraseIncompleteError
from app.types.images import GenerateImagesRequest
from tests.fakes import FakeGenerator, generate, make_services


def _seed(services, clock):
    generate(services, "alice", 2)
    generate(services, "alice2", 1)
    services.aging.age(as_of=clock.now + timedelta(days=31), user="alice", dry_run=False)
    generate(services, "alice", 1)


def test_dry_run_lists_every_version_and_deletes_nothing():
    services, s3, _, clock = make_services()
    _seed(services, clock)
    before = list(s3.versions)
    result = services.erase.erase("alice", dry_run=True)
    assert result.status == "planned" and result.audit_key is None
    keys = {v.key for v in result.versions}
    assert "flux/manifests/alice.jsonl" in keys
    assert any(k.startswith("flux/outputs/archive/alice/") for k in keys)
    assert any(k.startswith("flux/outputs/recent/alice/") for k in keys)
    assert not any("alice2" in k for k in keys)
    assert s3.versions == before


def test_apply_removes_every_version_and_writes_audit_without_prompts():
    services, s3, _, clock = make_services()
    _seed(services, clock)
    # A hidden version (delete marker) must go too.
    services.images.store._client.delete_object(
        Bucket="b", Key="flux/outputs/recent/alice/2026-03-15/extra.png")
    result = services.erase.erase("alice", dry_run=False)
    assert result.status == "completed" and result.remaining_versions == 0
    assert any(v.is_delete_marker for v in result.versions)
    assert s3.versions_under("flux/outputs/recent/alice/") == []
    assert s3.versions_under("flux/outputs/archive/alice/") == []
    assert s3.versions_under("flux/manifests/alice.jsonl") == []
    assert services.images.list_images("alice2")
    assert result.audit_key.startswith("flux/audit/erase/2026-03-15/")
    raw = s3.body(result.audit_key).decode()
    assert "a teapot" not in raw
    audit = json.loads(raw)
    assert audit["remaining_versions"] == 0 and audit["version_count"] == result.version_count
    records = services.erase.audit_records("alice")
    assert [r.erase_id for r in records] == [result.erase_id]
    assert services.erase.audit_records("alice2") == []


def test_erase_refused_while_a_job_targets_the_user():
    gate = threading.Event()

    class Slow(FakeGenerator):
        def generate(self, spec, on_step, on_stage=None):
            gate.wait(5)
            return super().generate(spec, on_step, on_stage)

    services, _, _, _ = make_services(Slow())
    services.submit_generation(GenerateImagesRequest(user="alice", prompt="x"))
    with pytest.raises(ConflictError):
        services.erase.erase("alice", dry_run=True)
    services.erase.erase("bob", dry_run=True)  # other users are unaffected
    gate.set()
    services.jobs.wait_idle(10)
    assert services.erase.erase("alice", dry_run=False).status == "completed"


def test_generation_refused_while_erasing():
    services, _, _, _ = make_services()
    services.erase._erasing.add("alice")
    with pytest.raises(ConflictError):
        services.submit_generation(GenerateImagesRequest(user="alice", prompt="x"))


def test_leftover_versions_mark_the_erase_incomplete():
    services, s3, _, _ = make_services()
    generate(services, "alice", 1)
    s3.fail_delete_for.add(".png")
    with pytest.raises(RuntimeError):
        services.erase.erase("alice", dry_run=False)


def test_incomplete_status_is_audited(monkeypatch):
    services, s3, _, _ = make_services()
    generate(services, "alice", 1)
    monkeypatch.setattr(services.images.store, "delete_versions", lambda versions: 0)
    with pytest.raises(EraseIncompleteError) as err:
        services.erase.erase("alice", dry_run=False)
    audit = json.loads(s3.body(err.value.audit_key))
    assert audit["status"] == "incomplete" and audit["remaining_versions"] == 3
