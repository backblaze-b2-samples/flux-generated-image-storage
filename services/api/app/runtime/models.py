from fastapi import APIRouter

from app.service.container import get_services
from app.types import ModelInfo

router = APIRouter()


@router.get("/models", response_model=list[ModelInfo])
def list_models():
    """The pinned FLUX.1 [schnell] weight sets and which one this device loads."""
    return get_services().models()
