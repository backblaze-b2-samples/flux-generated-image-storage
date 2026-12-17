"""FLUX.1 [schnell] text-to-image through Diffusers, on whatever accelerator is present.

torch and diffusers are imported lazily inside functions: the API, the unit
tests and CI run without the ML stack (requirements-model.txt adds it).

Device: `FLUX_DEVICE=auto` picks CUDA, then Apple MPS, then CPU (correct but
impractically slow). Weights: `FLUX_QUANT=auto` loads the official bf16 weights
on CUDA/CPU and the GGUF Q8_0 transformer on MPS (app/config/models.py).
Offload: `FLUX_CPU_OFFLOAD=auto` enables model CPU offload on CUDA devices with
less than 40 GB of VRAM. One pipeline is loaded per process.
"""

import logging
import os
import threading
from collections.abc import Callable
from typing import Any

from app.config.models import (
    HF_BASE_URL,
    MAX_SEQUENCE_LENGTH,
    FluxWeights,
    resolve_weights,
)
from app.repo.flux_progress import (
    loading_detail,
    loading_total,
    make_encode_hook,
    make_step_callback,
    module_names,
    move_components,
    weights_cached,
)
from app.types.generation import (
    DeviceProbe,
    GeneratedBatch,
    GenerationSpec,
    StageCallback,
    StepCallback,
)

logger = logging.getLogger(__name__)

DEVICE_CHOICES = ("auto", "cuda", "mps", "cpu")
OFFLOAD_CHOICES = ("auto", "on", "off")
OFFLOAD_AUTO_BELOW_GB = 40.0
MODEL_STACK_MISSING = (
    "The model stack is not installed: run "
    "`services/api/.venv/bin/pip install -r services/api/requirements-model.txt`."
)


def check_hf_endpoint(value: str | None) -> None:
    """Weights load only from huggingface.co: refuse any other HF_ENDPOINT."""
    if value and value.rstrip("/") != HF_BASE_URL:
        raise RuntimeError(
            f"HF_ENDPOINT={value!r} is not allowed: model weights load only from "
            f"{HF_BASE_URL}. Unset HF_ENDPOINT or set it to {HF_BASE_URL}."
        )


def select_device(
    preference: str,
    cuda_available: Callable[[], bool],
    mps_available: Callable[[], bool],
) -> str:
    """Resolve `FLUX_DEVICE` to a concrete device; never hard-requires a GPU."""
    pref = (preference or "auto").lower()
    if pref not in DEVICE_CHOICES:
        raise ValueError(f"FLUX_DEVICE must be one of {DEVICE_CHOICES}, got {preference!r}")
    if pref != "auto":
        return pref
    if cuda_available():
        return "cuda"
    if mps_available():
        return "mps"
    return "cpu"


def resolve_offload(setting: str, device: str, vram_gb: float | None) -> bool:
    """Whether to enable model CPU offload. Only meaningful on CUDA."""
    value = (setting or "auto").lower()
    if value not in OFFLOAD_CHOICES:
        raise ValueError(f"FLUX_CPU_OFFLOAD must be one of {OFFLOAD_CHOICES}, got {setting!r}")
    if value == "auto":
        return device == "cuda" and vram_gb is not None and vram_gb < OFFLOAD_AUTO_BELOW_GB
    return value == "on"


def _mps_available(torch: Any) -> bool:
    return bool(getattr(torch.backends, "mps", None)) and torch.backends.mps.is_available()


def probe_device(preference: str) -> DeviceProbe:
    """The device `FLUX_DEVICE` resolves to, and its VRAM on CUDA. Loads no weights."""
    try:
        import torch
    except ImportError:
        return DeviceProbe(None, error=MODEL_STACK_MISSING)
    try:
        device = select_device(preference, torch.cuda.is_available, lambda: _mps_available(torch))
    except ValueError as e:
        return DeviceProbe(None, error=str(e))
    if device != "cuda":
        return DeviceProbe(device)
    if not torch.cuda.is_available():
        return DeviceProbe(None, error="FLUX_DEVICE=cuda, but no CUDA device is available.")
    return DeviceProbe("cuda", torch.cuda.get_device_properties(0).total_memory / 1024**3)


def peak_memory_bytes(torch: Any, device: str) -> int | None:
    if device == "cuda":
        return int(torch.cuda.max_memory_allocated())
    if device == "mps":
        return int(torch.mps.driver_allocated_memory())
    return None


def _load_transformer(torch: Any, weights: FluxWeights) -> Any:
    """The GGUF transformer, or None to use the official bf16 one."""
    if weights.gguf_repo is None or weights.gguf_file is None:
        return None
    from diffusers import FluxTransformer2DModel, GGUFQuantizationConfig
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(weights.gguf_repo, weights.gguf_file, revision=weights.gguf_revision)
    return FluxTransformer2DModel.from_single_file(
        path,
        quantization_config=GGUFQuantizationConfig(compute_dtype=torch.bfloat16),
        torch_dtype=torch.bfloat16,
        config=weights.hf_repo,
        subfolder="transformer",
        revision=weights.revision,
    )


class FluxGenerator:
    """Holds at most one loaded FLUX pipeline and runs one generation at a time."""

    def __init__(self, device_pref: str = "auto", quant: str = "auto", cpu_offload: str = "auto"):
        self._device_pref = device_pref
        self._quant = quant
        self._cpu_offload = cpu_offload
        self._pipe: Any = None
        self._weights: FluxWeights | None = None
        self._device: str | None = None
        self._probe: DeviceProbe | None = None
        self._lock = threading.Lock()

    @property
    def loaded_weights_id(self) -> str | None:
        return self._weights.id if self._pipe is not None and self._weights else None

    @property
    def device(self) -> str | None:
        return self._device

    def probe(self) -> DeviceProbe:
        """Cached: the device does not change while the process runs."""
        if self._probe is None:
            self._probe = probe_device(self._device_pref)
        return self._probe

    def _load(self, on_stage: StageCallback) -> None:
        if self._pipe is not None:
            return
        check_hf_endpoint(os.environ.get("HF_ENDPOINT"))
        try:
            import torch
            from diffusers import FluxPipeline
        except ImportError as e:
            raise RuntimeError(MODEL_STACK_MISSING) from e

        device = select_device(
            self._device_pref, torch.cuda.is_available, lambda: _mps_available(torch)
        )
        weights = resolve_weights(self._quant, device)
        detail = loading_detail(weights, device, weights_cached(weights))
        has_gguf = weights.gguf_repo is not None and weights.gguf_file is not None
        vram_gb = None
        if device == "cuda":
            vram_gb = torch.cuda.get_device_properties(0).total_memory / 1024**3
        offload = resolve_offload(self._cpu_offload, device, vram_gb)
        # The part count is fixed before the first part, so "part N of M" never
        # changes its M mid-load.
        total = loading_total(has_gguf, offload)
        load_units = 2 if has_gguf else 1
        logger.info("Loading %s@%s (%s) on %s", weights.hf_repo, weights.revision,
                    weights.quantization, device)
        on_stage("loading", f"{detail}: transformer" if has_gguf else detail, 0, total)
        transformer = _load_transformer(torch, weights)
        extra = {"transformer": transformer} if transformer is not None else {}
        if has_gguf:
            on_stage("loading", f"{detail}: text encoders and VAE", 1, total)
        pipe = FluxPipeline.from_pretrained(
            weights.hf_repo, revision=weights.revision, torch_dtype=torch.bfloat16, **extra
        )
        if offload:
            on_stage("loading", "Enabling model CPU offload", load_units, total)
            pipe.enable_model_cpu_offload()
        else:
            # One reported unit per weight-holding component: the move onto
            # the device is tens of seconds on MPS, so show which one is moving.
            # pipe.to() afterwards finds every module in place and changes nothing.
            total = max(total, load_units + len(module_names(pipe.components)))
            move_components(
                pipe.components, device,
                lambda i, name: on_stage(
                    "loading", f"Moving the {name.replace('_', ' ')} onto {device}",
                    load_units + i, total,
                ),
            )
            pipe.to(device)
        self._pipe, self._weights, self._device = pipe, weights, device

    def generate(
        self,
        spec: GenerationSpec,
        on_step: StepCallback,
        on_stage: StageCallback | None = None,
    ) -> GeneratedBatch:
        stage: StageCallback = on_stage or (lambda *_args, **_kwargs: None)
        with self._lock:
            self._load(stage)
            import diffusers
            import torch

            device = self._device or "cpu"
            if device == "cuda":
                torch.cuda.reset_peak_memory_stats()

            # The pipeline runs CLIP, then T5, before the first step. A forward
            # hook on T5 ends this stage once the device finished it (step 0),
            # so the first denoising step reads as its own stage. Calling
            # encode_prompt() separately would change the output for a given
            # seed, so encoding stays inside the pipeline call.
            stage("encoding", "Running the CLIP and T5 text encoders")
            encoder = self._pipe.text_encoder_2 or self._pipe.text_encoder
            hook = encoder.register_forward_hook(
                make_encode_hook(torch, device, spec.num_inference_steps, on_step)
            )
            # One CPU generator per image: image i always uses seed + i, on any device.
            generators = [
                torch.Generator(device="cpu").manual_seed(spec.seed + i)
                for i in range(spec.num_images)
            ]
            try:
                result = self._pipe(
                    prompt=spec.prompt,
                    height=spec.height,
                    width=spec.width,
                    num_images_per_prompt=spec.num_images,
                    num_inference_steps=spec.num_inference_steps,
                    guidance_scale=spec.guidance_scale,
                    max_sequence_length=spec.max_sequence_length or MAX_SEQUENCE_LENGTH,
                    generator=generators,
                    callback_on_step_end=make_step_callback(
                        torch, device, spec.num_inference_steps, spec.num_images, on_step, stage
                    ),
                )
            finally:
                hook.remove()
            weights = self._weights
            assert weights is not None
            return GeneratedBatch(
                images=list(result.images),
                device=device,
                weights_id=weights.id,
                quantization=weights.quantization,
                revision=weights.revision,
                diffusers_version=diffusers.__version__,
                torch_version=torch.__version__,
                peak_memory_bytes=peak_memory_bytes(torch, device),
            )

