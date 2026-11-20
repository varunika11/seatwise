"""Run a strategy city by city: students may only be assigned to centers in their own city.

Pure Python (no database). The API's runner loads rows, calls allocate_all, saves the result.
"""

from collections import defaultdict
from dataclasses import dataclass

from app.allocation.metrics import compute_metrics
from app.allocation.strategies import ProblemTooLargeError, allocate

NO_CENTERS = "no_centers_in_city"
OVER_CAPACITY = "city_over_capacity"


def city_key(city):
    """Normalise a city name for matching ("Delhi " == "delhi")."""
    return str(city).strip().lower()


@dataclass
class RunResult:
    rows: list  # per student: {student_id, center_id, distance_km, reason}
    metrics: dict  # compute_metrics over all cities; per_center_load has center_id and city
    cities: list  # per city: {city, students, centers, seats, feasible}
    all_feasible: bool  # False if any city has fewer seats than students (or no centers)


def allocate_all(strategy, students, centers, seed=None):
    """Allocate every student within their city.

    students: list of {"id", "city", "lat", "lng"}
    centers:  list of {"id", "city", "lat", "lng", "capacity"}
    """
    students_by_city = defaultdict(list)  # city -> positions in `students`
    for i, s in enumerate(students):
        students_by_city[city_key(s["city"])].append(i)
    centers_by_city = defaultdict(list)  # city -> positions in `centers`
    for g, c in enumerate(centers):
        centers_by_city[city_key(c["city"])].append(g)

    n = len(students)
    assignment = [None] * n  # position in `centers`, or None
    distances = [None] * n
    reasons = [None] * n
    runtime_ms = 0.0
    cities = []

    for city in sorted(set(students_by_city) | set(centers_by_city)):
        s_idx = students_by_city.get(city, [])
        c_idx = centers_by_city.get(city, [])
        caps = [int(centers[g]["capacity"]) for g in c_idx]
        seats = sum(caps)
        # A city with students is feasible only if it has centers and enough seats.
        feasible = (bool(c_idx) and seats >= len(s_idx)) if s_idx else True
        cities.append({
            "city": city,
            "students": len(s_idx),
            "centers": len(c_idx),
            "seats": seats,
            "feasible": feasible,
        })
        if not s_idx:
            continue
        if not c_idx:
            for i in s_idx:
                reasons[i] = NO_CENTERS
            continue

        try:
            result = allocate(
                strategy,
                [(students[i]["lat"], students[i]["lng"]) for i in s_idx],
                [(centers[g]["lat"], centers[g]["lng"]) for g in c_idx],
                caps,
                seed=seed,
            )
        except ProblemTooLargeError as e:
            raise ProblemTooLargeError(f"city {city!r}: {e}") from e
        runtime_ms += result.runtime_ms

        # Map city-local indices back to positions in the full lists.
        for local_i, i in enumerate(s_idx):
            local_j = result.assignment[local_i]
            if local_j is None:
                reasons[i] = OVER_CAPACITY
            else:
                assignment[i] = c_idx[local_j]
                distances[i] = result.distances_km[local_i]

    metrics = compute_metrics(assignment, distances, [int(c["capacity"]) for c in centers], runtime_ms)
    for load in metrics["per_center_load"]:
        center = centers[load["center_index"]]
        load["center_id"] = center["id"]
        load["city"] = city_key(center["city"])

    rows = [
        {
            "student_id": s["id"],
            "center_id": None if assignment[i] is None else centers[assignment[i]]["id"],
            "distance_km": distances[i],
            "reason": reasons[i],
        }
        for i, s in enumerate(students)
    ]
    return RunResult(rows, metrics, cities, all(c["feasible"] for c in cities))
