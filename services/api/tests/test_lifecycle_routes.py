"""HTTP surface of the lifecycle routes, with fake services injected."""

from datetime import timedelta

import pytest

from app.service import container
from tests.fakes import generate, make_services


@pytest.fixture
def fake():
    services, s3, _gen, clock = make_services()
    container.set_services(services)
    return services, s3, clock


async def test_generate_poll_and_fetch(client, fake):
    services, _, _ = fake
    r = await client.post("/images", json={"user": "alice", "prompt": "teapot", "num_images": 2})
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    services.jobs.wait_idle(10)
    job = (await client.get(f"/jobs/{job_id}")).json()
    assert job["status"] == "succeeded" and len(job["links"]) == 2
    image_id = job["image_ids"][0]
    record = (await client.get(f"/users/alice/images/{image_id}")).json()
    assert record["tier"] == "recent" and record["ai_generated"] is True
    items = (await client.get("/images", params={"user": "alice"})).json()["items"]
    assert len(items) == 2
    link = await client.post(f"/users/alice/images/{image_id}/link",
                             json={"expires_in_seconds": 5})
    assert link.json()["expires_in_seconds"] == 60
    assert (await client.get("/jobs")).json()[0]["job_id"] == job_id
    assert (await client.get("/jobs/nope")).status_code == 404


async def test_erase_removes_completed_job_history_from_both_routes(client, fake):
    services, _, _ = fake
    alice = await client.post("/images", json={"user": "alice", "prompt": "private teapot"})
    bob = await client.post("/images", json={"user": "bob", "prompt": "public cup"})
    assert alice.status_code == bob.status_code == 202
    alice_id, bob_id = alice.json()["job_id"], bob.json()["job_id"]
    services.jobs.wait_idle(10)
    assert (await client.get(f"/jobs/{alice_id}")).json()["prompt"] == "private teapot"

    dry = await client.post("/users/alice/erase", json={})
    assert dry.status_code == 200 and dry.json()["status"] == "planned"
    assert (await client.get(f"/jobs/{alice_id}")).status_code == 200

    erased = await client.post("/users/alice/erase", json={"dry_run": False})
    assert erased.status_code == 200 and erased.json()["remaining_versions"] == 0
    jobs = (await client.get("/jobs")).json()
    assert [job["job_id"] for job in jobs] == [bob_id]
    assert "private teapot" not in str(jobs)
    assert (await client.get(f"/jobs/{alice_id}")).status_code == 404
    assert (await client.get(f"/jobs/{bob_id}")).json()["prompt"] == "public cup"
    assert services.jobs.succeeded == 2


async def test_validation_errors(client, fake):
    assert (await client.post("/images", json={"user": "Bad User", "prompt": "x"})).status_code == 422
    assert (await client.post("/images", json={"prompt": "x", "num_images": 5})).status_code == 422
    assert (await client.post("/images", json={"prompt": "x", "num_inference_steps": 8})).status_code == 422
    assert (await client.get("/users/alice/images/missing")).status_code == 404
    assert (await client.get("/images", params={"user": "UPPER"})).status_code == 400


async def test_age_users_erase_and_audit(client, fake):
    services, _, clock = fake
    (record,) = generate(services, "alice", 1)
    as_of = (clock.now + timedelta(days=31)).isoformat()
    dry = (await client.post("/age", json={"as_of": as_of})).json()
    assert dry["dry_run"] is True and len(dry["moves"]) == 1
    applied = (await client.post("/age", json={"as_of": as_of, "dry_run": False})).json()
    assert applied["moves"][0]["image_id"] == record.image_id
    progress = (await client.get("/age/progress")).json()
    assert progress["running"] is False and progress["moved"] == 1 and progress["due"] == 1
    users = (await client.get("/users")).json()
    assert users[0]["archive_count"] == 1
    plan = (await client.post("/users/alice/erase", json={})).json()
    assert plan["status"] == "planned" and plan["version_count"] >= 3
    done = (await client.post("/users/alice/erase", json={"dry_run": False})).json()
    assert done["status"] == "completed" and done["remaining_versions"] == 0
    audit = (await client.get("/audit/erase")).json()
    assert audit[0]["erase_id"] == done["erase_id"]
    assert (await client.get("/users")).json() == []


async def test_delete_image_route(client, fake):
    services, _, _ = fake
    (record,) = generate(services, "alice", 1)
    r = await client.delete(f"/users/alice/images/{record.image_id}")
    assert r.status_code == 200 and r.json()["deleted_versions"] == 2


async def test_models_route(client, fake):
    models = (await client.get("/models")).json()
    by_id = {m["id"]: m for m in models}
    assert by_id["bf16"]["active"] is True and by_id["gguf-q8"]["active"] is False
    assert by_id["gguf-q8"]["gguf_file"] == "flux1-schnell-Q8_0.gguf"
    assert by_id["bf16"]["step_options"] == [1, 2, 3, 4]


async def test_metrics_count_generated_images(client, fake):
    services, _, _ = fake
    generate(services, "alice", 3)
    text = (await client.get("/metrics")).text
    assert "images_generated_total 3" in text
