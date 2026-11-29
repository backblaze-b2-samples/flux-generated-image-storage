"""Age job: cutoff boundaries, month bucketing, ordering, orphans, idempotence."""

from datetime import timedelta

from tests.fakes import generate, make_services


def test_cutoff_boundary_and_dry_run():
    services, s3, _, clock = make_services()
    (record,) = generate(services, "alice", 1)
    before = list(s3.versions)
    exactly = clock.now + timedelta(days=30)
    result = services.aging.age(as_of=exactly - timedelta(seconds=1), dry_run=True)
    assert result.moves == [] and result.kept_count == 1
    result = services.aging.age(as_of=exactly, dry_run=True)
    assert [m.image_id for m in result.moves] == [record.image_id]
    assert result.moves[0].to_key.startswith("flux/outputs/archive/alice/2026-03/")
    assert result.orphans_removed == 0
    assert s3.versions == before


def test_apply_moves_verifies_and_rewrites_manifest():
    services, s3, _, clock = make_services()
    records = generate(services, "alice", 2)
    result = services.aging.age(as_of=clock.now + timedelta(days=31), dry_run=False)
    assert len(result.moves) == 2
    for old in records:
        assert s3.versions_under(old.output_key) == []
        assert s3.versions_under(old.metadata_key) == []
        moved = services.images.get("alice", old.image_id)
        assert moved.tier == "archive"
        assert moved.output_key.startswith("flux/outputs/archive/alice/2026-03/")
        assert s3.latest(moved.output_key).metadata["sha256"] == old.sha256
        link = services.links.link("alice", old.image_id)
        assert link.tier == "archive" and link.key == moved.output_key
    assert all(c["extra"] == {"MetadataDirective": "COPY"} for c in s3.copies)
    again = services.aging.age(as_of=clock.now + timedelta(days=31), dry_run=False)
    assert again.moves == []


def test_month_bucket_comes_from_created_at():
    services, _, _, clock = make_services()
    clock.now = clock.now.replace(month=1, day=31, hour=23)
    (record,) = generate(services, "alice", 1)
    clock.advance(days=60)
    result = services.aging.age(dry_run=False)
    assert result.moves[0].to_key.startswith("flux/outputs/archive/alice/2026-01/")
    assert services.images.get("alice", record.image_id).archived_at == clock.now


def test_younger_outputs_stay_recent_and_user_filter():
    services, _, _, clock = make_services()
    generate(services, "alice", 1)
    generate(services, "bob", 1)
    clock.advance(days=40)
    generate(services, "alice", 1)
    result = services.aging.age(user="alice", dry_run=False)
    assert len(result.moves) == 1 and result.kept_count == 1
    assert services.images.list_images("bob")[0].tier == "recent"


def test_orphans_are_removed_after_grace_and_not_while_a_job_runs():
    services, s3, _, clock = make_services()
    generate(services, "alice", 1)
    orphan = "flux/outputs/recent/alice/2026-03-15/20260315T120000Z-deadbeef.png"
    services.images.store.put(orphan, b"x", "image/png")
    assert services.aging.age(dry_run=False).orphans_removed == 0  # inside the grace window
    clock.advance(minutes=11)
    services.aging.busy_users = lambda: {"alice"}
    assert services.aging.age(dry_run=False).orphans_removed == 0
    services.aging.busy_users = set
    assert services.aging.age(dry_run=False).orphans_removed == 1
    assert s3.versions_under(orphan) == []


def test_older_than_days_override():
    services, _, _, clock = make_services()
    generate(services, "alice", 1)
    clock.advance(days=2)
    assert len(services.aging.age(older_than_days=1).moves) == 1
    assert services.aging.age(older_than_days=3).moves == []
