"""Progress a long run reports: model load parts, denoise steps synced to the
device, VAE decode, per-image uploads, and the age job's moves so far."""

import threading
from datetime import timedelta

from app.config.models import resolve_weights
from app.repo.flux_progress import (
    loading_detail,
    loading_total,
    make_encode_hook,
    make_step_callback,
    module_names,
    move_components,
    weights_cached,
)
from app.service.images import PreparedBatch
from app.service.jobs import JobQueue
from app.types.images import GenerateImagesRequest
from tests.fakes import generate, make_services


class FakeTorch:
    """Records device synchronizations, the only torch calls the callback makes."""

    def __init__(self, log):
        log_ = log

        class _Dev:
            def __init__(self, name):
                self._name = name

            def synchronize(self):
                log_.append(("sync", self._name))

        self.mps = _Dev("mps")
        self.cuda = _Dev("cuda")


def test_step_callback_syncs_device_before_reporting_and_flags_decode():
    log: list = []
    callback = make_step_callback(
        FakeTorch(log), "mps", 3, 2,
        on_step=lambda s, t: log.append(("step", s, t)),
        on_stage=lambda stage, detail, *rest: log.append(("stage", stage)),
    )
    for i in range(3):
        assert callback(None, i, None, {"latents": 1}) == {"latents": 1}
    assert log == [
        ("sync", "mps"), ("step", 1, 3),
        ("sync", "mps"), ("step", 2, 3),
        ("sync", "mps"), ("step", 3, 3), ("stage", "decoding"),
    ]


def test_loading_copy_says_download_only_when_weights_are_not_cached():
    weights = resolve_weights("auto", "mps")
    assert "cache" in loading_detail(weights, "mps", cached=True)
    assert "huggingface.co" not in loading_detail(weights, "mps", cached=True)
    assert "Downloading" in loading_detail(weights, "mps", cached=False)


def test_weights_cached_needs_every_checked_file():
    weights = resolve_weights("auto", "mps")
    assert weights_cached(weights, lambda repo, name, rev: f"/cache/{name}") is True
    assert weights_cached(weights, lambda repo, name, rev: None) is False

    def boom(repo, name, rev):
        raise RuntimeError("no hub")

    assert weights_cached(weights, boom) is False


def test_saving_reports_each_upload_then_the_manifest():
    services, _, _, _ = make_services()
    stages: list = []
    prepared = services.images.prepare(
        GenerateImagesRequest(user="alice", prompt="teapot", num_images=2)
    )
    services.images.run(prepared, lambda s, t: None,
                        lambda stage, detail, done=None, total=None:
                        stages.append((stage, detail, done, total)))
    saving = [s for s in stages if s[0] == "saving"]
    # One unit per object put (PNG, then its sidecar), then the manifest.
    assert [(done, total) for _, _, done, total in saving] == [
        (0, 5), (1, 5), (2, 5), (3, 5), (4, 5)
    ]
    details = [detail for _, detail, _, _ in saving]
    assert details[0].startswith("Uploading image 1 of 2 to B2: PNG (")
    assert details[1] == "Uploading image 1 of 2 to B2: metadata sidecar"
    assert details[2].startswith("Uploading image 2 of 2 to B2: PNG (")
    assert details[4] == "Writing the manifest lines"


def test_job_exposes_stage_counts_while_running():
    gate = threading.Event()
    seen = threading.Event()

    def runner(prepared, on_step, on_stage):
        on_stage("saving", "Uploading image 2 of 3", 1, 4)
        seen.set()
        gate.wait(5)
        return []

    queue = JobQueue(runner, lambda r: None)
    services, _, _, _ = make_services()
    prepared: PreparedBatch = services.images.prepare(
        GenerateImagesRequest(user="alice", prompt="x", num_images=1)
    )
    job = queue.submit(prepared)
    assert seen.wait(5)
    running = queue.get(job.job_id)
    assert (running.stage, running.stage_done, running.stage_total) == ("saving", 1, 4)
    gate.set()
    queue.wait_idle(5)
    done = queue.get(job.job_id)
    assert done.stage_done is None and done.stage_total is None


def test_age_progress_counts_moves_while_running_and_after():
    services, _, _, clock = make_services()
    generate(services, "alice", 2)
    snapshots = []
    original_copy = services.aging.store.copy

    def spying_copy(src, dst):
        snapshots.append(services.aging.progress())
        return original_copy(src, dst)

    services.aging.store.copy = spying_copy
    services.aging.age(as_of=clock.now + timedelta(days=31), dry_run=False)
    pngs = snapshots[::2]  # two copies per image: the PNG, then its sidecar
    assert [(p.running, p.due, p.moved) for p in pngs] == [(True, 2, 0), (True, 2, 1)]
    final = services.aging.progress()
    assert (final.running, final.due, final.moved, final.failed) == (False, 2, 2, 0)
    assert final.dry_run is False and final.finished_at is not None


def test_job_records_its_size_and_whether_it_loaded_the_model():
    def runner(prepared, on_step, on_stage):
        on_stage("loading", "Loading", 0, 3)
        on_stage("encoding", "Encoding")
        return []

    queue = JobQueue(runner, lambda r: None)
    services, _, _, _ = make_services()
    prepared = services.images.prepare(
        GenerateImagesRequest(user="alice", prompt="x", num_images=1, resolution="landscape")
    )
    job = queue.submit(prepared)
    assert job.loaded_model is False
    assert (job.width, job.height) == (prepared.spec.width, prepared.spec.height)
    queue.wait_idle(5)
    assert queue.get(job.job_id).loaded_model is True


def test_job_without_a_load_keeps_loaded_model_false():
    queue = JobQueue(lambda prepared, on_step, on_stage: [], lambda r: None)
    services, _, _, _ = make_services()
    prepared = services.images.prepare(GenerateImagesRequest(user="alice", prompt="x"))
    job = queue.submit(prepared)
    queue.wait_idle(5)
    assert queue.get(job.job_id).loaded_model is False


class FakeModule:
    def __init__(self, log, name):
        self._log, self._name = log, name

    def parameters(self):
        return iter(())

    def to(self, device):
        self._log.append(("to", self._name, device))
        return self


def test_move_components_moves_each_module_and_reports_before_each():
    log: list = []
    components = {
        "scheduler": object(), "tokenizer": object(),
        "text_encoder": FakeModule(log, "text_encoder"),
        "transformer": FakeModule(log, "transformer"),
        "vae": None,
    }
    assert module_names(components) == ["text_encoder", "transformer"]
    move_components(components, "mps", lambda i, name: log.append(("report", i, name)))
    assert log == [
        ("report", 0, "text_encoder"), ("to", "text_encoder", "mps"),
        ("report", 1, "transformer"), ("to", "transformer", "mps"),
    ]


def test_encode_hook_ends_encoding_once_the_device_finished_the_text_encoder():
    log: list = []
    hook = make_encode_hook(FakeTorch(log), "mps", 4, lambda s, t: log.append(("step", s, t)))
    # A forward hook that returns None leaves the encoder output untouched.
    assert hook(object(), ("ids",), "embeds") is None
    assert log == [("sync", "mps"), ("step", 0, 4)]


def test_loading_total_is_known_before_the_first_part():
    # GGUF: transformer file, then the pipeline, then one move per module.
    assert loading_total(has_gguf=True, offload=False) == 6
    assert loading_total(has_gguf=False, offload=False) == 5
    # CPU offload replaces the moves with one "enable offload" part.
    assert loading_total(has_gguf=True, offload=True) == 3
    assert loading_total(has_gguf=False, offload=True) == 2
