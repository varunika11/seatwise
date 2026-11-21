from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select, update

from app.auth import require_admin
from app.deps import get_session
from app.models import Allocation, AllocationRun, Center, Student
from app.schemas import AllocationPairOut, CenterLoadOut, RunDetailOut, RunIn, RunOut, UnassignedOut
from app.services.allocation_runner import NoDataError, run_strategies
from app.services.export import export_run_csv

router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_admin)])


def _run_out(run, cls=RunOut, **extra):
    m = run.metrics or {}
    return cls(
        id=run.id, strategy=run.strategy, status=run.status, seed=run.seed, is_published=run.is_published,
        created_at=run.created_at, runtime_ms=run.runtime_ms,
        assigned=m.get("assigned"), unassigned=m.get("unassigned"), total_km=m.get("total_km"),
        avg_km=m.get("avg_km"), max_km=m.get("max_km"), all_feasible=m.get("all_feasible"),
        error=m.get("error"), **extra,
    )


def _get_run(session, run_id):
    run = session.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return run


# Plain def: allocation is CPU work and runs in a worker thread.
@router.post("", response_model=list[RunOut], status_code=status.HTTP_201_CREATED)
def create_runs(body: RunIn | None = None, session=Depends(get_session)):
    """Run the chosen strategies now (synchronously) and store one run per strategy."""
    body = body or RunIn()
    try:
        runs = run_strategies(session, body.strategies, body.seed)
    except NoDataError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    for run in runs:
        session.refresh(run)  # load server-side defaults such as created_at
    return [_run_out(r) for r in runs]


@router.get("", response_model=list[RunOut])
def list_runs(session=Depends(get_session)):
    runs = session.scalars(select(AllocationRun).order_by(AllocationRun.id.desc())).all()
    return [_run_out(r) for r in runs]


@router.get("/{run_id}", response_model=RunDetailOut)
def get_run(run_id: int, session=Depends(get_session)):
    run = _get_run(session, run_id)
    m = run.metrics or {}
    centers = {c.id: c for c in session.scalars(select(Center))}
    load = [CenterLoadOut(center_code=centers[x["center_id"]].center_code, center_name=centers[x["center_id"]].name,
                          city=centers[x["center_id"]].city, assigned=x["assigned"], capacity=x["capacity"])
            for x in m.get("per_center_load", []) if x.get("center_id") in centers]
    unassigned = session.execute(
        select(Student, Allocation.reason).join(Allocation, Allocation.student_id == Student.id)
        .where(Allocation.run_id == run.id, Allocation.center_id.is_(None)).order_by(Student.external_id)
    ).all()
    cities = [{"city": c["city"], "students": c["students"], "centers": c["centers"], "seats": c["seats"],
               "feasible": c["feasible"]} for c in m.get("cities", [])]
    return _run_out(run, RunDetailOut, cities=cities, per_center_load=load, unassigned_students=[
        UnassignedOut(student_id=s.external_id, name=s.name, city=s.city, reason=reason) for s, reason in unassigned
    ])


@router.get("/{run_id}/allocations", response_model=list[AllocationPairOut])
def run_allocations(run_id: int, session=Depends(get_session)):
    """Student -> center pairs for the map (assigned students only)."""
    run = _get_run(session, run_id)
    rows = session.execute(
        select(Student, Center, Allocation.distance_km)
        .join(Allocation, Allocation.student_id == Student.id)
        .join(Center, Allocation.center_id == Center.id)
        .where(Allocation.run_id == run.id).order_by(Student.external_id)
    ).all()
    return [AllocationPairOut(student_id=s.external_id, student_lat=s.lat, student_lng=s.lng,
                              center_code=c.center_code, center_lat=c.lat, center_lng=c.lng, distance_km=d)
            for s, c, d in rows]


@router.post("/{run_id}/publish", response_model=RunOut)
def publish_run(run_id: int, session=Depends(get_session)):
    """Make this the run students see in lookup (and un-publish any other)."""
    run = _get_run(session, run_id)
    if run.status != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, f"only a completed run can be published (status: {run.status})")
    session.execute(update(AllocationRun).values(is_published=False))
    session.execute(update(AllocationRun).where(AllocationRun.id == run.id).values(is_published=True))
    session.commit()
    session.refresh(run)
    return _run_out(run)


@router.get("/{run_id}/export.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {}}, "description": "allocation CSV"}})
def export_run(run_id: int, session=Depends(get_session)):
    run = _get_run(session, run_id)
    filename = f"seatwise_run_{run.id}_{run.strategy}.csv"
    return Response(export_run_csv(session, run), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
