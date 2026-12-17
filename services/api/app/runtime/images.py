# Sync `def` handlers: the chain is blocking boto3 (see runtime/files.py).
# SECURITY: unauthenticated, single-tenant demo stance (docs/SECURITY.md). A
# "user" is a plain identifier string, not an authenticated account.
from typing import Literal

from fastapi import APIRouter

from app.runtime.errors import ERROR_RESPONSES, call
from app.service.container import get_services
from app.types import (
    DeleteImageResponse,
    GenerateImagesRequest,
    GenerationJob,
    ImageList,
    ImageRecord,
    LinkRequest,
    PresignedLink,
)

router = APIRouter()


@router.post("/images", response_model=GenerationJob, status_code=202, responses=ERROR_RESPONSES)
def generate_images(body: GenerateImagesRequest):
    """Queue a FLUX.1 [schnell] batch. Poll /jobs/{job_id} for progress and links."""
    return call(lambda: get_services().submit_generation(body))


@router.get("/images", response_model=ImageList, responses=ERROR_RESPONSES)
def list_images(
    user: str | None = None,
    tier: Literal["recent", "archive", "all"] = "all",
    q: str | None = None,
):
    """Manifest entries across users (or one), newest first; `q` matches prompt or id."""
    return ImageList(items=call(lambda: get_services().images.list_images(user, tier, q)))


@router.get(
    "/users/{user}/images/{image_id}", response_model=ImageRecord, responses=ERROR_RESPONSES
)
def get_image(user: str, image_id: str):
    """The manifest entry, resolved to the image's current key in either tier."""
    return call(lambda: get_services().images.get(user, image_id))


@router.delete(
    "/users/{user}/images/{image_id}",
    response_model=DeleteImageResponse,
    responses=ERROR_RESPONSES,
)
def delete_image(user: str, image_id: str):
    """Remove the manifest line, then every version of the PNG and its sidecar."""
    return call(lambda: get_services().images.delete(user, image_id))


@router.post(
    "/users/{user}/images/{image_id}/link",
    response_model=PresignedLink,
    responses=ERROR_RESPONSES,
)
def link_image(user: str, image_id: str, body: LinkRequest):
    """Short-lived presigned GET (inline image/png), TTL clamped to 60..3600 s."""
    return call(lambda: get_services().links.link(user, image_id, body.expires_in_seconds))
