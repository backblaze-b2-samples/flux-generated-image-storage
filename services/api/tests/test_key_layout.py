"""Key layout: one definition of every key, user-prefix isolation, explorer guard."""

from datetime import UTC, datetime

from app.config import layout

AT = datetime(2026, 3, 15, 12, 30, 5, tzinfo=UTC)


def test_recent_and_archive_keys():
    image_id = layout.make_image_id(AT, "0000abcd")
    assert image_id == "20260315T123005Z-0000abcd"
    assert layout.is_valid_image_id(image_id)
    assert layout.recent_keys("alice", image_id, AT) == (
        f"flux/outputs/recent/alice/2026-03-15/{image_id}.png",
        f"flux/outputs/recent/alice/2026-03-15/{image_id}.json",
    )
    assert layout.archive_keys("alice", image_id, AT) == (
        f"flux/outputs/archive/alice/2026-03/{image_id}.png",
        f"flux/outputs/archive/alice/2026-03/{image_id}.json",
    )


def test_manifest_and_audit_keys():
    assert layout.manifest_key("alice") == "flux/manifests/alice.jsonl"
    assert layout.user_from_manifest_key("flux/manifests/alice.jsonl") == "alice"
    assert layout.user_from_manifest_key("flux/manifests/Bad!.jsonl") is None
    assert layout.user_from_manifest_key("flux/outputs/x.jsonl") is None
    assert layout.erase_audit_key("e1", AT) == "flux/audit/erase/2026-03-15/e1.json"


def test_user_pattern():
    for ok in ("alice", "a", "user_1", "team-a", "0abc"):
        assert layout.is_valid_user(ok), ok
    for bad in ("", "Alice", "-a", "_a", "a/b", "a" * 64, "a b"):
        assert not layout.is_valid_user(bad), bad


def test_user_prefixes_never_match_a_longer_name():
    prefixes, manifest = layout.erase_scope("alice")
    alice2_png, _ = layout.recent_keys("alice2", "20260315T123005Z-00000001", AT)
    alice2_archive, _ = layout.archive_keys("alice2", "20260315T123005Z-00000001", AT)
    assert all(p.endswith("/") for p in prefixes)
    assert not any(alice2_png.startswith(p) or alice2_archive.startswith(p) for p in prefixes)
    assert manifest == "flux/manifests/alice.jsonl"
    assert not any(p.startswith(layout.AUDIT_PREFIX) for p in prefixes)


def test_guard_reason_covers_outputs_manifests_and_audit():
    assert "Library" in layout.guard_reason("flux/outputs/recent/a/2026-03-15/x.png")
    assert "Erase the user" in layout.guard_reason("flux/manifests/a.jsonl")
    assert "append-only" in layout.guard_reason("flux/audit/erase/2026-03-15/e.json")
    assert layout.guard_reason("flux/notes.txt") is None
    assert layout.guard_reason("other/file.png") is None
