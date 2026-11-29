# SECURITY: unauthenticated demo stance (docs/SECURITY.md): anyone who can reach
# the API can erase a user. Put an auth dependency on these routes in a real app.
from fastapi import APIRouter

from app.runtime.errors import ERROR_RESPONSES, call
from app.service.container import get_services
from app.types import EraseAuditRecord, EraseRequest, EraseResult

router = APIRouter()

_ERASE_RESPONSES: dict[int | str, dict] = {
    **ERROR_RESPONSES,
    500: {"description": "Versions remained after the erase; the detail names the audit record"},
}


@router.post("/users/{user}/erase", response_model=EraseResult, responses=_ERASE_RESPONSES)
def erase_user(user: str, body: EraseRequest):
    """Dry run lists every version to delete; apply deletes them and writes an audit record."""
    return call(lambda: get_services().erase.erase(user, body.dry_run))


@router.get("/audit/erase", response_model=list[EraseAuditRecord], responses=ERROR_RESPONSES)
def list_erase_audit(user: str | None = None):
    """Erase audit records, newest first."""
    return call(lambda: get_services().erase.audit_records(user))
