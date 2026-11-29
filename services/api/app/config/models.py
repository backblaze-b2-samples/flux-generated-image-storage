"""Pinned registry of the FLUX.1 [schnell] weight sets this sample can load.

Every entry names Hugging Face repositories AND exact 40-hex commits, so a
manifest line (quantization + revision) always points at the weights that
produced the image. Only Apache-2.0 weights are offered.

`FLUX_QUANT=auto` resolves per device: CUDA and CPU load the official bf16
weights; Apple MPS loads the GGUF Q8_0 transformer (about 12.7 GB instead of
23.8 GB) with every other component from the official repository, because the
full bf16 set does not fit Metal's working-set limit on a 36 GB Mac. Both paths
run the same Diffusers `FluxPipeline` code.

Weights load only from huggingface.co (see repo/flux_pipeline.py); nothing from
the model repositories is copied into this repo.
"""

from dataclasses import dataclass

HF_BASE_URL = "https://huggingface.co"
OFFICIAL_REPO = "black-forest-labs/FLUX.1-schnell"
OFFICIAL_REVISION = "169573f54945f633efbe126a40a5676b4228363c"
MODEL_NAME = "FLUX.1-schnell"
LICENSE = "apache-2.0"

# schnell is a timestep-distilled model: 1 to 4 steps, no classifier-free guidance.
STEP_OPTIONS: tuple[int, ...] = (1, 2, 3, 4)
DEFAULT_STEPS = 4
GUIDANCE_SCALE = 0.0
MAX_SEQUENCE_LENGTH = 256
MAX_BATCH = 4
QUANT_CHOICES = ("auto", "bf16", "gguf-q8")


@dataclass(frozen=True)
class ResolutionPreset:
    name: str
    width: int
    height: int


RESOLUTIONS: tuple[ResolutionPreset, ...] = (
    ResolutionPreset("512", 512, 512),
    ResolutionPreset("768", 768, 768),
    ResolutionPreset("1024", 1024, 1024),
    ResolutionPreset("landscape", 1024, 576),
    ResolutionPreset("portrait", 576, 1024),
)
# The live self-test and gpu_preflight.py run at 512; the form starts at 768
# locally, and the reference run on a 48 GB CUDA GPU uses 1024.
SELF_TEST_RESOLUTION = "512"
DEFAULT_RESOLUTION = "768"
REFERENCE_RESOLUTION = "1024"


@dataclass(frozen=True)
class FluxWeights:
    id: str
    label: str
    hf_repo: str
    revision: str
    license: str
    quantization: str
    used_on: str
    # GGUF transformer file, when the transformer is not the official bf16 one.
    gguf_repo: str | None = None
    gguf_file: str | None = None
    gguf_revision: str | None = None


WEIGHTS: dict[str, FluxWeights] = {
    w.id: w
    for w in (
        FluxWeights(
            id="bf16",
            label="FLUX.1 [schnell] bf16 (official weights)",
            hf_repo=OFFICIAL_REPO,
            revision=OFFICIAL_REVISION,
            license=LICENSE,
            quantization="bf16",
            used_on="CUDA (reference run), CPU",
        ),
        FluxWeights(
            id="gguf-q8",
            label="FLUX.1 [schnell] GGUF Q8_0 transformer",
            hf_repo=OFFICIAL_REPO,
            revision=OFFICIAL_REVISION,
            license=LICENSE,
            quantization="gguf-q8_0",
            used_on="Apple MPS (local correctness)",
            gguf_repo="city96/FLUX.1-schnell-gguf",
            gguf_file="flux1-schnell-Q8_0.gguf",
            gguf_revision="f495746ed9c5efcf4661f53ef05401dceadc17d2",
        ),
    )
}


def resolution(name: str) -> ResolutionPreset | None:
    return next((r for r in RESOLUTIONS if r.name == name), None)


def resolve_weights(setting: str, device: str) -> FluxWeights:
    """`FLUX_QUANT` plus the resolved device -> the registry entry to load."""
    value = (setting or "auto").lower()
    if value not in QUANT_CHOICES:
        raise ValueError(f"FLUX_QUANT must be one of {QUANT_CHOICES}, got {setting!r}")
    if value == "auto":
        value = "gguf-q8" if device == "mps" else "bf16"
    return WEIGHTS[value]


def is_pinned(revision: str) -> bool:
    """True when `revision` is the pinned official commit."""
    return revision == OFFICIAL_REVISION
