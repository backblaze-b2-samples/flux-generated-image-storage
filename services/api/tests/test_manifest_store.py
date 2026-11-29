"""Manifest append, rewrite, delete, and pruning of superseded versions."""

from tests.fakes import generate, make_services


def test_update_returns_saved_records_when_pruning_fails(caplog):
    services, s3, _, _ = make_services()
    first, second = generate(services, "alice", 2)
    s3.fail_delete_for.add("alice.jsonl")

    records = services.images.manifests.update(
        "alice", lambda rs: [r for r in rs if r.image_id != first.image_id]
    )

    assert records == [second]
    assert services.images.manifests.read("alice") == [second]
    assert len(s3.versions_under("flux/manifests/alice.jsonl")) == 2
    assert any(
        r.name == "app.repo.manifest_store" and r.exc_info is not None
        for r in caplog.records
    )


def test_manifest_keeps_only_its_latest_version():
    services, s3, _, _ = make_services()
    generate(services, "alice", 1)
    generate(services, "alice", 1)
    versions = s3.versions_under("flux/manifests/alice.jsonl")
    assert len(versions) == 1
    assert len(s3.body("flux/manifests/alice.jsonl").decode().splitlines()) == 2


def test_removing_the_last_line_deletes_the_manifest_entirely():
    services, s3, _, _ = make_services()
    (record,) = generate(services, "alice", 1)
    services.images.delete("alice", record.image_id)
    assert s3.versions_under("flux/manifests/alice.jsonl") == []
    assert services.users.summaries() == []


def test_user_summaries():
    services, _, _, _ = make_services()
    records = generate(services, "alice", 2)
    generate(services, "bob", 1)
    alice = next(u for u in services.users.summaries() if u.user == "alice")
    assert alice.image_count == 2 and alice.recent_count == 2 and alice.archive_count == 0
    assert alice.bytes_stored == sum(r.size_bytes for r in records)
    assert alice.manifest_key == "flux/manifests/alice.jsonl"
