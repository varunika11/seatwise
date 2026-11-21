from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select

from app.auth import client_key, normalize_name
from app.deps import get_session
from app.models import Allocation, AllocationRun, Center, Student
from app.schemas import LookupCenterOut, LookupIn, LookupOut

router = APIRouter(tags=["lookup"])

NOT_FOUND = "no student found with that ID and name"


@router.post("/lookup", response_model=LookupOut)
def lookup(body: LookupIn, request: Request, session=Depends(get_session)):
    """Public: a student finds their assigned center with their ID and name (from the published run)."""
    limiter = request.app.state.lookup_limiter
    key = client_key(request)
    if limiter.is_limited(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many lookups; try again in a minute")
    limiter.record(key)

    run = session.scalar(select(AllocationRun).where(AllocationRun.is_published.is_(True)))
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "results are not published yet")

    # Same case-insensitive ID rule as the CSV duplicate check.
    student = session.scalar(select(Student).where(func.lower(Student.external_id) == body.student_id.lower()))
    # Same message for a wrong ID and a wrong name, so the endpoint doesn't confirm which IDs exist.
    if student is None or normalize_name(student.name) != normalize_name(body.name):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)

    allocation = session.scalar(select(Allocation).where(Allocation.run_id == run.id,
                                                         Allocation.student_id == student.id))
    center = session.get(Center, allocation.center_id) if allocation and allocation.center_id else None
    return LookupOut(
        student_id=student.external_id, name=student.name, city=student.city,
        status="assigned" if center else "unassigned",
        center=LookupCenterOut(code=center.center_code, name=center.name, address=center.address,
                               lat=center.lat, lng=center.lng) if center else None,
        distance_km=allocation.distance_km if center else None,
        reason=allocation.reason if allocation else None,
    )
