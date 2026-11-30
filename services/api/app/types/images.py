"""Request and response models for images, users, jobs, models and links."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.types.base import ResponseModel

Tier = Literal["recent", "archive"]
TierFilter = Literal["recent", "archive", "all"]
JobStatus = Literal["queued", "running", "succeeded", "failed"]
JobStage = Literal["loading", "encoding", "generating", "decoding", "saving"]
ResolutionName = Literal["512", "768", "1024", "landscape", "portrait"]

# Mirrors app.config.layout.USER_PATTERN (types sits below config).
USER_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,62}$"


class ResolutionInfo(ResponseModel):
    name: str
    width: int
    height: int


class ModelInfo(ResponseModel):
    """One pinned weight set, and whether it is the one this API loads."""

    id: str
    label: str
    hf_repo: str
    revision: str = Field(description="Exact 40-hex commit of the official repository.")
    license: str
    quantization: str
    gguf_file: str | None = Field(description="GGUF transformer file; null for bf16.")
    gguf_revision: str | None
    resolutions: list[ResolutionInfo]
    step_options: list[int]
    max_batch: int
    default_resolution: str
    active: bool = Field(description="FLUX_QUANT resolves to this entry on this device.")
    loaded: bool
    device: str | None = Field(
        description="Device generation runs on (cuda, mps or cpu); null when unknown."
    )
    device_error: str | None = Field(
        default=None, description="Why the device could not be determined."
    )


class ImageRecord(ResponseModel):
    """One manifest line: everything needed to find and explain one image."""

    schema_version: int = 1
    image_id: str
    user: str
    prompt: str
    seed: int
    model: str
    model_revision: str
    quantization: str
    model_license: str
    diffusers_version: str | None
    torch_version: str | None
    device: str | None
    width: int
    height: int
    num_inference_steps: int
    guidance_scale: float
    batch_index: int
    output_key: str = Field(description="Current key of the PNG, in whichever tier it sits.")
    metadata_key: str = Field(description="Current key of the prompt-metadata sidecar JSON.")
    tier: Tier
    sha256: str
    size_bytes: int
    created_at: datetime
    archived_at: datetime | None = None
    ai_generated: bool = True
    generation_seconds: float


class ImageList(ResponseModel):
    items: list[ImageRecord]


class UserSummary(ResponseModel):
    user: str
    image_count: int
    recent_count: int
    archive_count: int
    bytes_stored: int = Field(description="Bytes of the user's PNGs, from the manifest.")
    manifest_key: str
    last_generated_at: datetime | None


class GenerateImagesRequest(BaseModel):
    """Text-to-image request. Omitting `seed` picks a random one that is still recorded."""

    user: str = Field(default="demo-user", pattern=USER_PATTERN)
    prompt: str = Field(min_length=1, max_length=2000)
    num_images: int = Field(default=2, ge=1, le=4)
    seed: int | None = Field(default=None, ge=0, le=2**32 - 5)
    resolution: ResolutionName = "768"
    num_inference_steps: int = Field(default=4, ge=1, le=4)


class PresignedLink(ResponseModel):
    image_id: str
    url: str
    expires_at: datetime
    expires_in_seconds: int
    key: str
    tier: Tier


class LinkRequest(BaseModel):
    expires_in_seconds: int | None = Field(
        default=None, description="Clamped to 60..3600; defaults to PRESIGN_TTL_SECONDS."
    )


class GenerationJob(ResponseModel):
    job_id: str
    user: str
    prompt: str
    status: JobStatus
    num_images: int
    stage: JobStage | None = Field(
        default=None, description="What a running job is doing now; null when not running."
    )
    stage_detail: str | None = None
    stage_done: int | None = Field(
        default=None,
        description="Units of the current stage finished (model parts while loading, uploads "
        "plus the manifest while saving); null when the stage has no count.",
    )
    stage_total: int | None = None
    loaded_model: bool = Field(
        default=False,
        description="Whether this job loaded the model before generating (the first job after "
        "the API starts); its progress bar then gives loading the first share.",
    )
    width: int = Field(default=0, description="Output width in pixels; 0 when unknown.")
    height: int = Field(default=0, description="Output height in pixels; 0 when unknown.")
    step: int
    total_steps: int
    image_ids: list[str] = Field(default_factory=list)
    links: list[PresignedLink] = Field(
        default_factory=list, description="Short-lived links to the new images on success."
    )
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class DeleteImageResponse(ResponseModel):
    image_id: str
    deleted_keys: list[str]
    deleted_versions: int
