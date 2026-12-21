"""Age job vs erase and delete, per-image failures, and the two-tier sweep."""

import threading
import time
from datetime import timedelta

from tests.fakes import generate, make_services

LATER = timedelta(days=31)


def _wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition never became true"
        time.sleep(0.01)


def _hook_first_copy(services, action):
    """Run `action` once, right after the age job's first server-side copy."""
    store = services.images.store
    original = store.copy
    fired = []

    def copy(src, dst):
        original(src, dst)
        if not fired:
            fired.append(True)
            action()

    store.copy = copy


def test_erase_during_an_age_move_waits_and_then_removes_everything():
    services, s3, _, clock = make_services()
    generate(services, "alice", 2)
    erased = []
    eraser = threading.Thread(target=lambda: erased.append(services.erase.erase("alice", False)))

    def start_erase():
        eraser.start()
        # The erase marks the user, then blocks on the user lock the age job holds.
        _wait_until(lambda: services.erase.is_erasing("alice"))

    _hook_first_copy(services, start_erase)
    services.aging.age(as_of=clock.now + LATER, dry_run=False)
    eraser.join(5)
    assert erased and erased[0].status == "completed"
    assert s3.versions_under("flux/outputs/recent/alice/") == []
    assert s3.versions_under("flux/outputs/archive/alice/") == []
    assert s3.versions_under("flux/manifests/alice.jsonl") == []


def test_age_skips_a_user_being_erased():
    services, s3, _, clock = make_services()
    generate(services, "alice", 1)
    generate(services, "bob", 1)
    services.erase._erasing.add("alice")
    result = services.aging.age(as_of=clock.now + LATER, dry_run=False)
    assert result.skipped_users == ["alice"]
    assert [m.user for m in result.moves] == ["bob"]
    assert s3.versions_under("flux/outputs/archive/alice/") == []


def test_delete_during_an_age_move_leaves_no_copy_behind():
    services, s3, _, clock = make_services()
    (record,) = generate(services, "alice", 1)
    deleter = threading.Thread(target=lambda: services.images.delete("alice", record.image_id))

    def start_delete():
        deleter.start()
        time.sleep(0.05)  # the delete is now waiting on the user lock

    _hook_first_copy(services, start_delete)
    services.aging.age(as_of=clock.now + LATER, dry_run=False)
    deleter.join(5)
    assert s3.versions_under("flux/outputs/recent/alice/") == []
    assert s3.versions_under("flux/outputs/archive/alice/") == []
    assert services.images.list_images("alice") == []


def test_line_removed_mid_move_drops_the_archive_copies_and_is_not_counted():
    services, s3, _, clock = make_services()
    (record,) = generate(services, "alice", 1)
    # The user lock is reentrant, so this simulates a removal inside the move.
    _hook_first_copy(services, lambda: services.images.manifests.remove("alice", record.image_id))
    result = services.aging.age(as_of=clock.now + LATER, dry_run=False)
    assert result.moves == []
    assert s3.versions_under("flux/outputs/archive/alice/") == []


def test_copy_timeout_is_reported_and_other_images_still_move():
    from botocore.exceptions import ReadTimeoutError

    services, s3, _, clock = make_services()
    first, second = generate(services, "alice", 2)
    original = s3.copy

    def copy(**kwargs):
        if first.image_id in kwargs["CopySource"]["Key"]:
            raise ReadTimeoutError(endpoint_url="https://s3.example.backblazeb2.com")
        original(**kwargs)

    s3.copy = copy
    result = services.aging.age(as_of=clock.now + LATER, dry_run=False)
    assert [f.image_id for f in result.failures] == [first.image_id]
    assert "timeout" in result.failures[0].error.lower()
    assert [m.image_id for m in result.moves] == [second.image_id]
    assert services.images.get("alice", first.image_id).tier == "recent"
    assert services.images.get("alice", second.image_id).tier == "archive"
    assert s3.body(first.output_key).startswith(b"\x89PNG")


def test_one_failed_move_is_reported_and_the_rest_still_move():
    services, _s3, _, clock = make_services()
    first, second = generate(services, "alice", 2)
    store = services.images.store
    original = store.copy

    def copy(src, dst):
        if first.image_id in src:
            raise RuntimeError("B2 copy failed")
        original(src, dst)

    store.copy = copy
    result = services.aging.age(as_of=clock.now + LATER, dry_run=False)
    assert [f.image_id for f in result.failures] == [first.image_id]
    assert "B2 copy failed" in result.failures[0].error
    assert [m.image_id for m in result.moves] == [second.image_id]
    assert services.images.get("alice", first.image_id).tier == "recent"
    assert services.images.get("alice", second.image_id).tier == "archive"


def test_sweep_removes_archive_orphans_and_prunes_stale_archive_versions():
    services, s3, _, clock = make_services()
    (record,) = generate(services, "alice", 1)
    services.aging.age(as_of=clock.now + LATER, dry_run=False)
    moved = services.images.get("alice", record.image_id)
    store = services.images.store
    # A re-copy leaves a noncurrent version under a referenced archive key.
    store.put(moved.output_key, s3.body(moved.output_key), "image/png",
              dict(s3.latest(moved.output_key).metadata))
    orphan = "flux/outputs/archive/alice/2026-03/20260301T000000Z-deadbeef.png"
    store.put(orphan, b"x", "image/png")
    young = services.aging.age(dry_run=False)
    assert young.orphans_removed == 0 and young.stale_versions_pruned == 1
    clock.advance(minutes=11)
    old = services.aging.age(dry_run=False)
    assert old.orphans_removed == 1
    assert s3.versions_under(orphan) == []
    assert len(s3.versions_under(moved.output_key)) == 1
    assert services.links.link("alice", record.image_id).key == moved.output_key


def test_all_users_run_sweeps_outputs_of_a_user_without_a_manifest():
    services, s3, _, clock = make_services()
    ghost = "flux/outputs/recent/ghost/2026-03-15/20260315T120000Z-0000beef.png"
    services.images.store.put(ghost, b"x", "image/png")
    clock.advance(minutes=11)
    preview = services.aging.age(dry_run=True)
    assert preview.orphan_keys == [ghost] and preview.orphans_removed == 0
    assert s3.versions_under(ghost)  # a dry run deletes nothing
    applied = services.aging.age(dry_run=False)
    assert applied.orphan_keys == [ghost] and applied.orphans_removed == 1
    assert s3.versions_under(ghost) == []


def test_dry_run_lists_stale_archive_versions_without_pruning():
    services, s3, _, clock = make_services()
    (record,) = generate(services, "alice", 1)
    services.aging.age(as_of=clock.now + LATER, dry_run=False)
    moved = services.images.get("alice", record.image_id)
    services.images.store.put(moved.output_key, s3.body(moved.output_key), "image/png",
                              dict(s3.latest(moved.output_key).metadata))
    preview = services.aging.age(dry_run=True)
    assert [v.key for v in preview.stale_versions] == [moved.output_key]
    assert preview.stale_versions_pruned == 0
    assert len(s3.versions_under(moved.output_key)) == 2


def test_sidecar_copy_with_the_wrong_size_fails_that_move():
    services, _s3, _, clock = make_services()
    (record,) = generate(services, "alice", 1)
    store = services.images.store
    original = store.copy

    def copy(src, dst):
        original(src, dst)
        if dst.endswith(".json"):
            store.put(dst, b"{}", "application/json")  # truncated sidecar

    store.copy = copy
    result = services.aging.age(as_of=clock.now + LATER, dry_run=False)
    assert [f.image_id for f in result.failures] == [record.image_id]
    assert "Sidecar" in result.failures[0].error
    assert services.images.get("alice", record.image_id).tier == "recent"
