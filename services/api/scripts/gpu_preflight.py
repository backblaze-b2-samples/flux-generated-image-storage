"""Load the resolved FLUX.1 [schnell] configuration, generate 2 images at 512x512 in
4 steps, and print one JSON object: device, GPU name, quantization, peak memory,
seconds per image and images per minute. Nothing is written to B2.

  cd services/api && .venv/bin/python scripts/gpu_preflight.py

Exits non-zero if generation fails or, on CUDA with bf16 weights and no CPU
offload, peak memory exceeds 46 GiB (the headroom a 48 GB A40 needs). Its output
fills the README "Tested configuration" table.
"""

import dataclasses
import os
import sys
import time

from _bootstrap import out_json

from app.config import settings
from app.config.models import GUIDANCE_SCALE, MAX_SEQUENCE_LENGTH, SELF_TEST_RESOLUTION, resolution
from app.repo.flux_pipeline import FluxGenerator, resolve_offload
from app.types.generation import GenerationSpec

PEAK_LIMIT_BYTES = 46 * 1024**3


def _noop(_step: int, _total: int) -> None:
    return None


def main() -> int:
    preset = resolution(SELF_TEST_RESOLUTION)
    if preset is None:
        raise SystemExit(f"Unknown self-test resolution {SELF_TEST_RESOLUTION}")
    spec = GenerationSpec(
        prompt="A ceramic teapot on a wooden table in morning light, product photo",
        seed=42, num_images=2, width=preset.width, height=preset.height,
        num_inference_steps=4, guidance_scale=GUIDANCE_SCALE,
        max_sequence_length=MAX_SEQUENCE_LENGTH,
    )
    gen = FluxGenerator(settings.flux_device, settings.flux_quant, settings.flux_cpu_offload)
    probe = gen.probe()
    report: dict = {
        "device": probe.device,
        "vram_gb": round(probe.vram_gb, 1) if probe.vram_gb else None,
        "hf_endpoint": os.environ.get("HF_ENDPOINT") or "https://huggingface.co",
    }
    if probe.device is None:
        out_json(report | {"ok": False, "error": probe.error})
        return 1
    try:
        load_started = time.monotonic()
        # Warm-up: loads (and on the first run downloads) the weights.
        gen.generate(dataclasses.replace(spec, num_images=1, num_inference_steps=1), _noop)
        load_seconds = time.monotonic() - load_started
        started = time.monotonic()
        batch = gen.generate(spec, _noop)
        elapsed = time.monotonic() - started
    except Exception as e:
        out_json(report | {"ok": False, "error": str(e)})
        return 1
    gpu_name = None
    if batch.device == "cuda":
        import torch

        gpu_name = torch.cuda.get_device_name(0)
    offload = resolve_offload(settings.flux_cpu_offload, batch.device, probe.vram_gb)
    peak = batch.peak_memory_bytes
    over = (
        batch.device == "cuda" and batch.weights_id == "bf16" and not offload
        and peak is not None and peak > PEAK_LIMIT_BYTES
    )
    out_json(report | {
        "ok": not over,
        "gpu_name": gpu_name,
        "weights": batch.weights_id,
        "quantization": batch.quantization,
        "model_revision": batch.revision,
        "cpu_offload": offload,
        "resolution": f"{spec.width}x{spec.height}",
        "steps": spec.num_inference_steps,
        "images": len(batch.images),
        "peak_memory_gib": round(peak / 1024**3, 2) if peak is not None else None,
        "first_load_seconds": round(load_seconds, 1),
        "seconds_per_image": round(elapsed / len(batch.images), 2),
        "images_per_minute": round(len(batch.images) / elapsed * 60, 2),
        "diffusers_version": batch.diffusers_version,
        "torch_version": batch.torch_version,
    })
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
