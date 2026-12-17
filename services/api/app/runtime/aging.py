from fastapi import APIRouter

from app.runtime.errors import ERROR_RESPONSES, call
from app.service.container import get_services
from app.types import AgeJobRequest, AgeJobResult, AgeProgress

router = APIRouter()


@router.post("/age", response_model=AgeJobResult, responses=ERROR_RESPONSES)
def run_age_job(body: AgeJobRequest):
    """Move outputs older than N days to the archive prefix. Dry run by default."""
    aging = get_services().aging
    return call(lambda: aging.age(body.user, body.older_than_days, body.as_of, body.dry_run))


@router.get("/age/progress", response_model=AgeProgress)
def age_progress():
    """Counts of the latest age run in this process; poll it while a real run is pending."""
    return get_services().aging.progress()
