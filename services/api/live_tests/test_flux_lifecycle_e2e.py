"""Live self-test: the real FLUX.1 [schnell] model against the real B2 test bucket.

Opt-in only (markers `live` and `gpu`, plus RUN_LIVE_GPU_TESTS=1):

  RUN_LIVE_GPU_TESTS=1 pnpm test:live:gpu

Runs at 512x512 in 4 steps with two throwaway users, `selftest-<run id>-a` and
`-b`, through the same services the API uses: generate, age (dry run then
applied), stay-recent check, erase (dry run then applied), B2 standards. Every
delete is scoped to those users' prefixes and this run's audit records.
"""

import hashlib
import os
import secrets
import urllib.request
from datetime import timedelta
from pathlib import Path

import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

from app.config import layout, settings  # noqa: E402
from app.repo.b2_client import get_s3_client  # noqa: E402
from app.repo.flux_pipeline import FluxGenerator  # noqa: E402
from app.service.container import Services, build_services  # noqa: E402
from app.service.images import utcnow  # noqa: E402
from app.types.images import GenerateImagesRequest, ImageRecord  # noqa: E402

pytestmark = [pytest.mark.live, pytest.mark.gpu]


def _fetch(url: str) -> tuple[int, str, bytes]:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.status, r.headers.get("Content-Type", ""), r.read()


def _generate(s: Services, user: str, n: int) -> list[ImageRecord]:
    job = s.submit_generation(
        GenerateImagesRequest(user=user, prompt="A ceramic teapot on a wooden table, product photo",
                              num_images=n, resolution="512", num_inference_steps=4)
    )
    s.jobs.wait_idle(3600)
    done = s.jobs.get(job.job_id)
    assert done is not None and done.status == "succeeded", done and done.error
    for link in done.links:
        status, ctype, body = _fetch(link.url)
        assert status == 200 and ctype.startswith("image/png")
        record = s.images.get(user, link.image_id)
        assert hashlib.sha256(body).hexdigest() == record.sha256
    return [s.images.get(user, i) for i in done.image_ids]


def test_flux_lifecycle_end_to_end():
    if os.environ.get("RUN_LIVE_GPU_TESTS") != "1":
        pytest.skip("set RUN_LIVE_GPU_TESTS=1 to run the real model against real B2")
    run = secrets.token_hex(3)
    user_a, user_b = f"selftest-{run}-a", f"selftest-{run}-b"
    s = build_services(
        get_s3_client(), settings.b2_bucket_name,
        FluxGenerator(settings.flux_device, settings.flux_quant, settings.flux_cpu_offload),
    )
    store = s.images.store
    audit_keys: list[str] = []
    try:
        # 1. Generate 2 for A and 1 for B; keys under recent/<user>/<today>/, checksums match.
        a_records = _generate(s, user_a, 2)
        b_records = _generate(s, user_b, 1)
        today = utcnow().strftime("%Y-%m-%d")
        for r in a_records + b_records:
            assert r.output_key.startswith(f"{layout.user_recent_prefix(r.user)}{today}/")
            head = store.head(r.output_key)
            assert head is not None and head.metadata["sha256"] == r.sha256
            assert head.metadata["ai-generated"] == "true"

        # 2. Age dry run in the future: proposes all 3 moves, moves nothing.
        future = utcnow() + timedelta(days=settings.archive_after_days + 1)
        moved_users = {user_a, user_b}
        dry_moves = [m for u in moved_users for m in s.aging.age(u, as_of=future).moves]
        assert len(dry_moves) == 3
        assert all(store.head(r.output_key) for r in a_records + b_records)

        # 3. Age applied: archive keys, no version left at the recent keys, links work.
        for u in moved_users:
            s.aging.age(u, as_of=future, dry_run=False)
        for old in a_records + b_records:
            now = s.images.get(old.user, old.image_id)
            month = old.created_at.strftime("%Y-%m")
            assert now.output_key.startswith(f"{layout.user_archive_prefix(old.user)}{month}/")
            assert store.key_versions(old.output_key) == []
            link = s.links.link(old.user, old.image_id)
            status, _, body = _fetch(link.url)
            assert status == 200 and hashlib.sha256(body).hexdigest() == old.sha256

        # 4. One more for A; aging "now" keeps it recent.
        (fresh,) = _generate(s, user_a, 1)
        assert s.aging.age(user_a, dry_run=False).moves == []
        assert s.images.get(user_a, fresh.image_id).tier == "recent"

        # 5. Erase A dry run lists every version; nothing is deleted.
        plan = s.erase.erase(user_a, dry_run=True)
        assert plan.version_count >= 7  # 3 PNGs + 3 sidecars + the manifest
        assert store.head(layout.manifest_key(user_a)) is not None

        # 6. Erase A applied: zero versions and markers remain; audit record; B intact.
        done = s.erase.erase(user_a, dry_run=False)
        assert done.audit_key
        audit_keys.append(done.audit_key)
        assert s.erase.scope_versions(user_a) == []
        assert done.audit_key.startswith(f"{layout.ERASE_AUDIT_PREFIX}{today}/")
        audit = next(r for r in s.erase.audit_records(user_a) if r.erase_id == done.erase_id)
        assert audit.remaining_versions == 0 and audit.version_count == plan.version_count
        assert s.images.get(user_b, b_records[0].image_id).tier == "archive"

        # 7. B2 standards on the live client.
        client = get_s3_client()
        assert client.meta.config.user_agent_extra == "b2ai-flux-generation-output-lifecycle"
        assert client.meta.endpoint_url == f"https://s3.{settings.b2_region}.backblazeb2.com"
    finally:
        cleanup = s.erase.erase(user_b, dry_run=False) if s.erase.scope_versions(user_b) else None
        if cleanup and cleanup.audit_key:
            audit_keys.append(cleanup.audit_key)
        if s.erase.scope_versions(user_a):
            erased = s.erase.erase(user_a, dry_run=False)
            if erased.audit_key:
                audit_keys.append(erased.audit_key)
        for key in audit_keys:
            store.delete_versions(store.key_versions(key))
