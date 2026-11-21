"""Load the dataset from the database, run strategies city by city, store the runs."""

from sqlalchemy import insert, select

from app.allocation.citywise import allocate_all
from app.allocation.strategies import ProblemTooLargeError
from app.models import Allocation, AllocationRun, Center, Student


class NoDataError(ValueError):
    """There is nothing to allocate yet."""


def run_strategies(session, strategies, seed):
    """Run each strategy on the current centers and students; one stored run per strategy."""
    centers = session.scalars(select(Center)).all()
    students = session.scalars(select(Student)).all()
    if not centers or not students:
        raise NoDataError("upload centers and students first")

    center_inputs = [{"id": c.id, "city": c.city_key, "lat": c.lat, "lng": c.lng, "capacity": c.capacity}
                     for c in centers]
    student_inputs = [{"id": s.id, "city": s.city_key, "lat": s.lat, "lng": s.lng} for s in students]

    runs = []
    for strategy in strategies:
        try:
            result = allocate_all(strategy, student_inputs, center_inputs, seed=seed)
        except ProblemTooLargeError as e:
            # One strategy failing (too big for min_total) doesn't stop the others.
            run = AllocationRun(strategy=strategy, status="failed", seed=seed, metrics={"error": str(e)})
            session.add(run)
            runs.append(run)
            continue

        metrics = dict(result.metrics, cities=result.cities, all_feasible=result.all_feasible)
        run = AllocationRun(strategy=strategy, status="done", seed=seed,
                            metrics=metrics, runtime_ms=result.metrics["runtime_ms"])
        session.add(run)
        session.flush()  # assigns run.id for the allocation rows
        session.execute(insert(Allocation), [
            {"run_id": run.id, "student_id": row["student_id"], "center_id": row["center_id"],
             "distance_km": row["distance_km"], "reason": row["reason"]}
            for row in result.rows
        ])
        runs.append(run)

    session.commit()
    return runs
