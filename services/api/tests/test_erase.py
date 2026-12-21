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


def test_erase_clears_failed_job_prompt_too():
    services, _, _, _ = make_services(FakeGenerator(fail=True))
    job = services.submit_generation(GenerateImagesRequest(user="alice", prompt="private failure"))
    services.jobs.wait_idle(10)
    assert services.jobs.get(job.job_id).status == "failed"

    result = services.erase.erase("alice", dry_run=False)
    assert result.remaining_versions == 0 and result.version_count == 0
    assert services.jobs.get(job.job_id) is None
    assert services.jobs.list() == []
    assert services.jobs.failed == 1


def test_generation_refused_while_erasing():
    services, _, _, _ = make_services()
    services.erase._erasing.add("alice")
    with pytest.raises(ConflictError):
        services.submit_generation(GenerateImagesRequest(user="alice", prompt="x"))


def test_partial_batch_failure_is_audited_as_incomplete():
    """B2 refuses some deletes: the erase still re-lists, audits and answers incomplete."""
    services, s3, _, _ = make_services()
    generate(services, "alice", 2)
    s3.fail_delete_for.add(".png")
    with pytest.raises(EraseIncompleteError) as err:
        services.erase.erase("alice", dry_run=False)
    audit_key = err.value.audit_key
    assert audit_key.startswith("flux/audit/erase/")
    audit = json.loads(s3.body(audit_key))
    assert audit["status"] == "incomplete"
    assert audit["remaining_versions"] == 2  # the two PNGs B2 refused
    assert {r["key"].rsplit(".", 1)[1] for r in audit["remaining"]} == {"png"}
    # `deleted` lists only what B2 confirmed: the sidecars and the manifest.
    assert not any(r["key"].endswith(".png") for r in audit["deleted"])
    assert len(audit["deleted"]) == audit["version_count"] - 2
    assert s3.versions_under("flux/manifests/alice.jsonl") == []
    assert [r.status for r in services.erase.audit_records("alice")] == ["incomplete"]


async def test_incomplete_erase_returns_500_with_the_audit_key(client):
    from app.service import container

    services, s3, _, _ = make_services()
    container.set_services(services)
    generate(services, "alice", 1)
    s3.fail_delete_for.add(".png")
    r = await client.post("/users/alice/erase", json={"dry_run": False})
    assert r.status_code == 500
    assert "flux/audit/erase/" in r.json()["detail"]


def test_submit_racing_an_erase_is_refused_and_leaves_nothing_behind():
    """A generate request that arrives during the erase's busy check must not slip in.

    The hook fires inside the erase's busy check and starts a submit on another
    thread. It must block until the erase has marked the user, then get 409; the
    delete step waits for that outcome, so the erase cannot finish first.
    """
    services, s3, _, _ = make_services()
    generate(services, "alice", 1)
    outcome: list[object] = []
    submit_done = threading.Event()

    def racing_submit():
        try:
            outcome.append(
                services.submit_generation(GenerateImagesRequest(user="alice", prompt="late"))
            )
        except ConflictError as e:
            outcome.append(e)
        finally:
            submit_done.set()

    racer = threading.Thread(target=racing_submit)
    original_busy = services.erase.busy_users

    def busy_hook() -> set[str]:
        busy = original_busy()
        racer.start()
        # Give the racer every chance to enqueue before the user is marked.
        submit_done.wait(0.3)
        return busy

    store = services.images.store
    original_delete = store.delete_versions

    def delete_hook(versions):
        assert submit_done.wait(5), "racing submit never finished"
        return original_delete(versions)

    services.erase.busy_users = busy_hook
    store.delete_versions = delete_hook
    result = services.erase.erase("alice", dry_run=False)
    racer.join(5)
    services.jobs.wait_idle(10)

    assert result.status == "completed"
    assert len(outcome) == 1 and isinstance(outcome[0], ConflictError)
    assert services.jobs.list() == []
    assert s3.versions_under("flux/outputs/recent/alice/") == []
    assert s3.versions_under("flux/manifests/alice.jsonl") == []


def test_submit_queued_before_the_erase_wins_and_the_erase_is_refused():
    """The other ordering: a submit that enqueues first makes the erase answer 409."""
    gate = threading.Event()

    class Slow(FakeGenerator):
        def generate(self, spec, on_step, on_stage=None):
            gate.wait(5)
            return super().generate(spec, on_step, on_stage)

    services, s3, _, _ = make_services(Slow())
    services.submit_generation(GenerateImagesRequest(user="alice", prompt="first"))
    with pytest.raises(ConflictError):
        services.erase.erase("alice", dry_run=False)
    gate.set()
    services.jobs.wait_idle(10)
    assert services.erase.erase("alice", dry_run=False).status == "completed"
    assert s3.versions_under("flux/outputs/recent/alice/") == []


def test_transport_error_mid_batch_still_writes_the_audit(monkeypatch):
    from app.repo import output_store

    monkeypatch.setattr(output_store, "_DELETE_BATCH", 2)
    services, s3, _, _ = make_services()
    generate(services, "alice", 2)  # 2 PNGs + 2 sidecars + manifest = 5 versions
    s3.transport_error_on_delete_call = 2
    with pytest.raises(EraseIncompleteError) as err:
        services.erase.erase("alice", dry_run=False)
    audit = json.loads(s3.body(err.value.audit_key))
    assert audit["status"] == "incomplete"
    assert len(audit["deleted"]) == 2  # only the first batch was confirmed
    assert audit["remaining_versions"] == 3 and len(audit["remaining"]) == 3


def test_later_batches_still_run_after_a_refused_one(monkeypatch):
    from app.repo import output_store

    monkeypatch.setattr(output_store, "_DELETE_BATCH", 1)
    services, s3, _, _ = make_services()
    generate(services, "alice", 1)
    s3.fail_delete_for.add(".png")
    with pytest.raises(EraseIncompleteError) as err:
        services.erase.erase("alice", dry_run=False)
    audit = json.loads(s3.body(err.value.audit_key))
    assert audit["remaining_versions"] == 1
    assert len(audit["deleted"]) == 2  # sidecar and manifest batches still ran


def test_failed_relist_writes_an_incomplete_audit_with_unknown_remaining():
    services, s3, _, _ = make_services()
    generate(services, "alice", 1)
    s3.fail_list_versions_after = s3._list_version_calls + 3  # the plan's three listings
    with pytest.raises(EraseIncompleteError) as err:
        services.erase.erase("alice", dry_run=False)
    assert "unknown number" in err.value.detail
    audit = json.loads(s3.body(err.value.audit_key))
    assert audit["status"] == "incomplete" and audit["remaining_versions"] is None
    assert len(audit["deleted"]) == audit["version_count"]


def test_audit_write_failure_still_answers_incomplete(caplog):
    services, s3, _, _ = make_services()
    generate(services, "alice", 1)
    s3.fail_put_for.add(".json")
    with pytest.raises(EraseIncompleteError) as err:
        services.erase.erase("alice", dry_run=False)
    assert "could not be written" in err.value.detail
    assert "AUDIT WRITE FAILED" in caplog.text
