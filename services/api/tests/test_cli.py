"""The flux_store.py CLI drives the same services as the API."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import flux_store

from tests.fakes import make_services


def _run(capsys, services, argv: list[str]) -> dict:
    args = flux_store.build_parser().parse_args(argv)
    flux_store.COMMANDS[args.command](services, args)
    return json.loads(capsys.readouterr().out)


def test_generate_age_link_erase_report(capsys, tmp_path):
    services, s3, _, _ = make_services()
    prompts = tmp_path / "prompts.txt"
    prompts.write_text("# comment\na teapot\na cup\n")
    gen = _run(capsys, services, ["generate", "--users", "a,b", "--prompts-file", str(prompts),
                                  "--per-user", "5", "--resolution", "512"])
    assert gen["images"] == 10 and gen["jobs"] == 4 and len(gen["image_ids"]["a"]) == 5
    first = gen["image_ids"]["a"][0]
    age = _run(capsys, services, ["age", "--as-of", "2026-05-01T00:00:00+00:00"])
    assert age["dry_run"] is True and len(age["moves"]) == 10
    _run(capsys, services, ["age", "--as-of", "2026-05-01T00:00:00+00:00", "--apply"])
    found = _run(capsys, services, ["lookup", "a", first])
    assert found["tier"] == "archive"
    link = _run(capsys, services, ["link", "a", first, "--ttl", "120"])
    assert link["expires_in_seconds"] == 120
    report = _run(capsys, services, ["report"])
    assert report["images"] == 10 and set(report["bytes_stored_per_user"]) == {"a", "b"}
    erased = _run(capsys, services, ["erase", "a", "--apply"])
    assert erased["status"] == "completed"
    assert s3.versions_under("flux/outputs/archive/a/") == []


def test_age_and_erase_default_to_dry_run():
    args = flux_store.build_parser().parse_args(["erase", "a"])
    assert args.apply is False
    with pytest.raises(SystemExit):
        flux_store.build_parser().parse_args(["generate", "--users", "a"])
