"""Pinned registry, device and weight resolution, HF_ENDPOINT guard, B2 client identity."""

import re

import pytest

from app.config import models
from app.repo.flux_pipeline import (
    check_hf_endpoint,
    probe_device,
    resolve_offload,
    select_device,
)

HEX40 = re.compile(r"^[0-9a-f]{40}$")


def test_every_registry_entry_is_pinned_and_apache():
    assert models.WEIGHTS
    for w in models.WEIGHTS.values():
        assert HEX40.fullmatch(w.revision), w.id
        assert w.license == "apache-2.0", w.id
        if w.gguf_repo:
            assert HEX40.fullmatch(w.gguf_revision or ""), w.id
            assert w.gguf_file and w.gguf_file.endswith(".gguf")
    assert models.HF_BASE_URL == "https://huggingface.co"


def test_schnell_settings():
    assert models.STEP_OPTIONS == (1, 2, 3, 4)
    assert models.GUIDANCE_SCALE == 0.0
    assert models.MAX_SEQUENCE_LENGTH == 256
    assert [r.name for r in models.RESOLUTIONS] == ["512", "768", "1024", "landscape", "portrait"]
    assert models.resolution("landscape").width == 1024
    assert models.resolution("nope") is None


@pytest.mark.parametrize(
    ("setting", "device", "expected"),
    [("auto", "cuda", "bf16"), ("auto", "mps", "gguf-q8"), ("auto", "cpu", "bf16"),
     ("bf16", "mps", "bf16"), ("gguf-q8", "cuda", "gguf-q8")],
)
def test_resolve_weights(setting, device, expected):
    assert models.resolve_weights(setting, device).id == expected


def test_resolve_weights_rejects_unknown():
    with pytest.raises(ValueError):
        models.resolve_weights("fp8", "cuda")


def test_hf_endpoint_guard():
    check_hf_endpoint(None)
    check_hf_endpoint("https://huggingface.co")
    check_hf_endpoint("https://huggingface.co/")
    with pytest.raises(RuntimeError, match=r"huggingface\.co"):
        check_hf_endpoint("https://hf-mirror.example.com")


def test_device_autodetect_order_and_override():
    yes, no = (lambda: True), (lambda: False)
    assert select_device("auto", yes, yes) == "cuda"
    assert select_device("auto", no, yes) == "mps"
    assert select_device("auto", no, no) == "cpu"
    assert select_device("cpu", yes, yes) == "cpu"
    with pytest.raises(ValueError):
        select_device("tpu", yes, yes)


def test_offload_resolution():
    assert resolve_offload("auto", "cuda", 24.0) is True
    assert resolve_offload("auto", "cuda", 48.0) is False
    assert resolve_offload("auto", "mps", None) is False
    assert resolve_offload("on", "mps", None) is True
    assert resolve_offload("off", "cuda", 24.0) is False


def test_probe_without_torch_reports_why(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_torch(name, *args, **kwargs):
        if name == "torch":
            raise ImportError("no torch")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_torch)
    probe = probe_device("auto")
    assert probe.device is None
    assert "requirements-model.txt" in probe.error


def test_s3_client_identity_and_endpoint(monkeypatch):
    from app.config import settings
    from app.repo import b2_client

    region = "test-region-001"  # deliberately not a real B2 region
    monkeypatch.setattr(settings, "b2_region", region)
    b2_client.get_s3_client.cache_clear()
    client = b2_client.get_s3_client()
    assert client.meta.config.user_agent_extra == "b2ai-flux-generation-output-lifecycle"
    assert client.meta.endpoint_url == f"https://s3.{region}.backblazeb2.com"
