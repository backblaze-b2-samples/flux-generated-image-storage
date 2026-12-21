"""Batch generation through the job queue: keys, metadata, manifest, links, failure."""

import json

import pytest
from botocore.exceptions import ReadTimeoutError

from app.repo.image_encode import read_png_text
from app.service.errors import InvalidRequestError, NotFoundError
from app.service.links import clamp_ttl
from app.types.generation import DeviceProbe
from app.types.images import GenerateImagesRequest
from tests.fakes import FakeGenerator, generate, make_services


def test_batch_lands_under_recent_with_metadata_and_manifest():
    services, s3, gen, _ = make_services()
    records = generate(services, "alice", 2, seed=10, resolution="512")
    assert {r.seed for r in records} == {10, 11}
    for r in records:
        assert r.output_key.startswith("flux/outputs/recent/alice/2026-03-15/")
        assert r.output_key.endswith(".png") and r.metadata_key.endswith(".json")
        meta = s3.latest(r.output_key).metadata
        assert meta["ai-generated"] == "true"
        assert meta["sha256"] == r.sha256
        assert meta["seed"] == str(r.seed)
        assert "prompt" not in meta
        assert s3.latest(r.output_key).content_type == "image/png"
        text = read_png_text(s3.body(r.output_key))
        assert text["image_id"] == r.image_id and text["ai_generated"] == "true"
        sidecar = json.loads(s3.body(r.metadata_key))
        assert sidecar["prompt"] == "a teapot" and "output_key" not in sidecar
    assert gen.calls[0].guidance_scale == 0.0
    assert gen.calls[0].width == 512
    manifest = s3.body("flux/manifests/alice.jsonl").decode().splitlines()
    assert len(manifest) == 2


def test_omitted_seed_is_random_but_recorded():
    services, _, _, _ = make_services()
    records = generate(services, "alice", 3)
    assert sorted(r.seed for r in records) == [1234, 1235, 1236]


def test_job_returns_short_lived_links():
    services, s3, _, _ = make_services()
    generate(services, "alice", 2)
    job = services.jobs.list()[0]
    assert len(job.links) == 2
    assert all(link.expires_in_seconds == 900 for link in job.links)
    assert s3.presigned[-1]["params"]["ResponseContentType"] == "image/png"


def test_failed_generation_leaves_no_object_and_no_manifest():
    services, s3, _, _ = make_services(FakeGenerator(fail=True))
    job = services.submit_generation(GenerateImagesRequest(user="alice", prompt="x"))
    services.jobs.wait_idle(10)
    assert services.jobs.get(job.job_id).status == "failed"
    assert s3.versions == []


def test_failed_upload_cleans_up_every_written_version():
    services, s3, _, _ = make_services()
    s3.fail_put_for.add(".json")
    job = services.submit_generation(GenerateImagesRequest(user="alice", prompt="x"))
    services.jobs.wait_idle(10)
    assert services.jobs.get(job.job_id).status == "failed"
    assert s3.versions == []


def test_lost_manifest_put_response_preserves_committed_batch():
    services, s3, _, _ = make_services()
    put_object = s3.put_object

    def commit_then_lose_response(**kwargs):
        put_object(**kwargs)
        if kwargs["Key"].endswith(".jsonl"):
            raise ReadTimeoutError(endpoint_url="https://s3.example.backblazeb2.com")

    s3.put_object = commit_then_lose_response
    job = services.submit_generation(
        GenerateImagesRequest(user="alice", prompt="x", num_images=2)
    )
    services.jobs.wait_idle(10)

    assert services.jobs.get(job.job_id).status == "failed"
    records = services.images.manifests.read("alice")
    assert len(records) == 2
    for record in records:
        assert s3.body(record.output_key).startswith(b"\x89PNG\r\n\x1a\n")
        assert json.loads(s3.body(record.metadata_key))["image_id"] == record.image_id


def test_failed_manifest_put_preserves_outputs_until_age_reconciles():
    services, s3, _, clock = make_services()
    s3.fail_put_for.add(".jsonl")
    job = services.submit_generation(GenerateImagesRequest(user="alice", prompt="x"))
    services.jobs.wait_idle(10)

    assert services.jobs.get(job.job_id).status == "failed"
    assert services.images.manifests.read("alice") == []
    output_keys = s3.live_keys("flux/outputs/recent/alice/")
    assert len(output_keys) == 4
    assert services.aging.age(dry_run=False).orphans_removed == 0

    clock.advance(minutes=11)
    assert services.aging.age(dry_run=False).orphans_removed == 4
    assert s3.live_keys("flux/outputs/recent/alice/") == []
    assert s3.versions_under("flux/outputs/recent/alice/") == []


def test_generation_keeps_objects_when_manifest_pruning_fails():
    services, s3, _, _ = make_services()
    previous = generate(services, "alice", 1)
    s3.fail_delete_for.add("alice.jsonl")

    records = generate(services, "alice", 1, prompt="a blue cup")

    assert services.images.manifests.read("alice") == [*previous, *records]
    assert len(s3.versions_under("flux/manifests/alice.jsonl")) == 2
    for record in [*previous, *records]:
        assert s3.body(record.output_key).startswith(b"\x89PNG\r\n\x1a\n")
        sidecar = json.loads(s3.body(record.metadata_key))
        assert sidecar["image_id"] == record.image_id
        assert sidecar["prompt"] == record.prompt


def test_no_device_refuses_before_queueing():
    services, _, _, _ = make_services(FakeGenerator(device_probe=DeviceProbe(None, error="no")))
    with pytest.raises(InvalidRequestError):
        services.submit_generation(GenerateImagesRequest(user="alice", prompt="x"))


def test_delete_one_image_removes_every_version_and_its_line():
    services, s3, _, _ = make_services()
    first, second = generate(services, "alice", 2)
    result = services.images.delete("alice", first.image_id)
    assert result.deleted_versions == 2
    assert s3.versions_under(first.output_key) == []
    assert s3.versions_under(first.metadata_key) == []
    with pytest.raises(NotFoundError):
        services.images.get("alice", first.image_id)
    assert services.images.get("alice", second.image_id)


def test_list_filters_by_user_tier_and_query():
    services, _, _, _ = make_services()
    generate(services, "alice", 1, prompt="red teapot")
    generate(services, "bob", 1, prompt="blue cup")
    assert len(services.images.list_images()) == 2
    assert [r.user for r in services.images.list_images("bob")] == ["bob"]
    assert len(services.images.list_images(q="TEAPOT")) == 1
    assert services.images.list_images(tier="archive") == []


def test_ttl_clamping():
    assert clamp_ttl(None, 900) == 900
    assert clamp_ttl(5, 900) == 60
    assert clamp_ttl(99999, 900) == 3600
    assert clamp_ttl(300, 900) == 300
