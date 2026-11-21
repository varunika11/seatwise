from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.auth import require_admin
from app.deps import get_session
from app.models import AllocationRun, Center, Student
from app.schemas import CitySummary, DatasetSummaryOut

router = APIRouter(prefix="/dataset", tags=["dataset"], dependencies=[Depends(require_admin)])


@router.get("/summary", response_model=DatasetSummaryOut)
def dataset_summary(session=Depends(get_session)):
    """Per city: students, centers, seats, and whether every student can get a seat."""
    student_counts = dict(session.execute(
        select(Student.city_key, func.count()).group_by(Student.city_key)).all())
    center_rows = session.execute(
        select(Center.city_key, func.count(), func.sum(Center.capacity)).group_by(Center.city_key)).all()
    centers = {key: (n, int(seats)) for key, n, seats in center_rows}
    # Show the city as written in the CSV (centers first, then students).
    display = dict(session.execute(select(Student.city_key, func.min(Student.city)).group_by(Student.city_key)).all())
    display.update(session.execute(select(Center.city_key, func.min(Center.city)).group_by(Center.city_key)).all())

    cities = []
    for key in sorted(set(student_counts) | set(centers)):
        n_students = student_counts.get(key, 0)
        n_centers, seats = centers.get(key, (0, 0))
        feasible = n_students == 0 or (n_centers > 0 and seats >= n_students)
        cities.append(CitySummary(city=display.get(key, key), students=n_students, centers=n_centers,
                                  seats=seats, feasible=feasible))

    published = session.scalar(select(AllocationRun.id).where(AllocationRun.is_published.is_(True)))
    return DatasetSummaryOut(
        cities=cities,
        total_students=sum(c.students for c in cities),
        total_centers=sum(c.centers for c in cities),
        total_seats=sum(c.seats for c in cities),
        runs=session.scalar(select(func.count()).select_from(AllocationRun)),
        published_run_id=published,
    )
