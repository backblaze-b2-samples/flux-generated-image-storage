from fastapi import APIRouter

from app.runtime.errors import ERROR_RESPONSES, call
from app.service.container import get_services
from app.types import UserSummary

router = APIRouter()


@router.get("/users", response_model=list[UserSummary], responses=ERROR_RESPONSES)
def list_users():
    """Every user with a manifest, with image counts per tier and bytes stored."""
    return call(lambda: get_services().users.summaries())
