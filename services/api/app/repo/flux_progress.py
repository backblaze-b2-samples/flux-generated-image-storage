"""Progress reporting for a FLUX run: weight-cache check, loading copy, and a
denoising-step callback that waits for the device before it reports a step.

Torch-free: the callback receives the torch module from flux_pipeline, so the
unit tests drive it with a fake.
"""

from collections.abc import Callable
from typing import Any

from app.config.models import FluxWeights
from app.types.generation import StageCallback, StepCallback

# Looks up one file in the local Hugging Face cache: (repo, filename, revision) -> path or None.
CacheLookup = Callable[[str, str, str | None], Any]


def _hub_cache_lookup(repo: str, filename: str, revision: str | None) -> Any:
    from huggingface_hub import try_to_load_from_cache

    found = try_to_load_from_cache(repo, filename, revision=revision)
    return found if isinstance(found, str) else None


def weights_cached(weights: FluxWeights, lookup: CacheLookup | None = None) -> bool:
    """Best effort: whether the pinned files are already in the local HF cache.

    Checks the pipeline index and, for a GGUF entry, the GGUF file. Any lookup
    error counts as "not cached", which only changes the loading copy.
    """
    find = lookup or _hub_cache_lookup
    files = [(weights.hf_repo, "model_index.json", weights.revision)]
    if weights.gguf_repo and weights.gguf_file:
        files.append((weights.gguf_repo, weights.gguf_file, weights.gguf_revision))
    try:
        return all(find(repo, name, rev) for repo, name, rev in files)
    except Exception:
        return False


def loading_detail(weights: FluxWeights, device: str, cached: bool) -> str:
    if cached:
        return f"Loading {weights.label} onto {device} from the local Hugging Face cache"
    return (
        f"Downloading {weights.label} from huggingface.co (first run only), "
        f"then loading it onto {device}"
    )


def synchronize(torch: Any, device: str) -> None:
    """Wait for queued GPU work: MPS and CUDA run asynchronously to Python."""
    if device == "cuda":
        torch.cuda.synchronize()
    elif device == "mps":
        torch.mps.synchronize()


def make_encode_hook(
    torch: Any, device: str, total_steps: int, on_step: StepCallback
) -> Callable[..., None]:
    """Forward hook for the last text encoder (T5): ends the encoding stage.

    It waits for the device, then reports step 0, so the first denoising step
    shows as its own stage instead of being counted as prompt encoding. It
    returns None, which leaves the encoder output (and the pixels) unchanged.
    """

    def _hook(_module: Any, _args: Any, _output: Any) -> None:
        synchronize(torch, device)
        on_step(0, total_steps)

    return _hook


def make_step_callback(
    torch: Any,
    device: str,
    total_steps: int,
    num_images: int,
    on_step: StepCallback,
    on_stage: StageCallback,
) -> Callable[[Any, int, Any, dict], dict]:
    """`callback_on_step_end` that reports a step only once the device finished it.

    Without the sync, Python races ahead of the GPU queue: every step reads as
    done within a second and the real denoising time shows up later, after the
    last step. After the last step the pipeline decodes latents with the VAE.
    """

    def _callback(_pipe: Any, step: int, _timestep: Any, callback_kwargs: dict) -> dict:
        synchronize(torch, device)
        on_step(step + 1, total_steps)
        if step + 1 == total_steps:
            plural = "image" if num_images == 1 else f"{num_images} images"
            on_stage("decoding", f"Decoding the {plural} with the VAE")
        return callback_kwargs

    return _callback


# The weight-holding components of a FluxPipeline, moved one by one.
PIPELINE_MODULES = ("vae", "text_encoder", "text_encoder_2", "transformer")


def loading_total(has_gguf: bool, offload: bool) -> int:
    """Parts a model load reports, known before the first one starts.

    The GGUF transformer file (when used), the pipeline load, then either one
    move per module or a single "enable CPU offload" part.
    """
    return (2 if has_gguf else 1) + (1 if offload else len(PIPELINE_MODULES))


def module_names(components: dict[str, Any]) -> list[str]:
    """The pipeline components that hold weights (torch modules), in pipeline order.

    Duck-typed so this stays torch-free: tokenizers and the scheduler have no
    `parameters()` and stay where they are.
    """
    return [
        name for name, component in components.items()
        if component is not None and hasattr(component, "parameters") and hasattr(component, "to")
    ]


def move_components(
    components: dict[str, Any], device: str, report: Callable[[int, str], None]
) -> None:
    """Move each weight-holding component onto `device`, reporting before each.

    Same result as `pipe.to(device)` (which also moves module by module), but a
    multi-GB move shows which component is in flight instead of one long stall.
    """
    for index, name in enumerate(module_names(components)):
        report(index, name)
        components[name].to(device)
