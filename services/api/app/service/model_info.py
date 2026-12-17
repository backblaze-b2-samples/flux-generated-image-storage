"""The pinned weight registry as the API reports it, marked for this device."""

from app.config.models import (
    DEFAULT_RESOLUTION,
    MAX_BATCH,
    RESOLUTIONS,
    STEP_OPTIONS,
    WEIGHTS,
    resolve_weights,
)
from app.types.generation import ImageGenerator
from app.types.images import ModelInfo, ResolutionInfo


def list_models(generator: ImageGenerator, quant_setting: str) -> list[ModelInfo]:
    probe = generator.probe()
    active_id: str | None = None
    error = probe.error
    if probe.device is not None:
        try:
            active_id = resolve_weights(quant_setting, probe.device).id
        except ValueError as e:
            error = str(e)
    loaded = generator.loaded_weights_id
    resolutions = [ResolutionInfo(name=r.name, width=r.width, height=r.height) for r in RESOLUTIONS]
    return [
        ModelInfo(
            id=w.id,
            label=w.label,
            hf_repo=w.hf_repo,
            revision=w.revision,
            license=w.license,
            quantization=w.quantization,
            gguf_file=w.gguf_file,
            gguf_revision=w.gguf_revision,
            resolutions=resolutions,
            step_options=list(STEP_OPTIONS),
            max_batch=MAX_BATCH,
            default_resolution=DEFAULT_RESOLUTION,
            active=w.id == active_id,
            loaded=loaded == w.id,
            device=probe.device,
            device_error=error,
        )
        for w in WEIGHTS.values()
    ]
