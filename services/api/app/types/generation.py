"""Plain data passed between the image service and an image generator.

Kept free of torch so the service layer and the unit tests never import the ML
stack. Generated images travel as PIL images (Pillow is a base dependency).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class GenerationSpec:
    prompt: str
    seed: int
    num_images: int
    width: int
    height: int
    num_inference_steps: int
    guidance_scale: float
    max_sequence_length: int


@dataclass
class GeneratedBatch:
    """`images[i]` was generated with seed `spec.seed + i`."""

    images: list[Any]
    device: str
    weights_id: str
    quantization: str
    revision: str
    diffusers_version: str | None = None
    torch_version: str | None = None
    peak_memory_bytes: int | None = None
    extra: dict[str, str] = field(default_factory=dict)


# Called after each denoising step with (step, total_steps).
StepCallback = Callable[[int, int], None]
# Called when a generation enters a stage: (stage, optional human-readable detail).
# Stages: "loading" (first-run download and load), "generating", "saving".
StageCallback = Callable[[str, str | None], None]


@dataclass(frozen=True)
class DeviceProbe:
    """The accelerator generation would run on, found without loading weights.

    `device` is None when it cannot be determined (for example, torch is not
    installed); `error` then says why.
    """

    device: str | None
    vram_gb: float | None = None
    error: str | None = None


class ImageGenerator(Protocol):
    @property
    def loaded_weights_id(self) -> str | None: ...

    @property
    def device(self) -> str | None: ...

    def probe(self) -> DeviceProbe: ...

    def generate(
        self,
        spec: GenerationSpec,
        on_step: StepCallback,
        on_stage: StageCallback | None = None,
    ) -> GeneratedBatch: ...
