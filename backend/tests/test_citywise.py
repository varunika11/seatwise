import functools
import json

import pytest

from app.allocation import strategies
from app.allocation.citywise import NO_CENTERS, OVER_CAPACITY, allocate_all
from app.allocation.strategies import STRATEGIES, ProblemTooLargeError

ALL_STRATEGIES = pytest.mark.parametrize("strategy", list(STRATEGIES))


def center(cid, city, lat, lng, capacity):
    return {"id": cid, "city": city, "lat": lat, "lng": lng, "capacity": capacity}


def student(sid, city, lat, lng):
    return {"id": sid, "city": city, "lat": lat, "lng": lng}


# Two far-apart cities, interleaved in the input lists on purpose.
CENTERS = [
    center("DEL-1", "Delhi", 28.60, 77.20, 3),
    center("MUM-1", "Mumbai", 19.07, 72.87, 3),
    center("DEL-2", "Delhi", 28.70, 77.10, 3),
    center("MUM-2", "Mumbai", 19.10, 72.90, 3),
]
STUDENTS = [
    student("S1", "Delhi", 28.61, 77.21),
    student("S2", "Mumbai", 19.08, 72.88),
    student("S3", "Delhi", 28.69, 77.11),
    student("S4", "Mumbai", 19.09, 72.89),
    student("S5", "Delhi", 28.65, 77.15),
]
CITY_OF = {c["id"]: c["city"] for c in CENTERS}


@ALL_STRATEGIES
def test_students_stay_in_their_city(strategy):
    result = allocate_all(strategy, STUDENTS, CENTERS, seed=1)
    for s, row in zip(STUDENTS, result.rows):
        assert row["student_id"] == s["id"]  # input order kept
        assert row["center_id"] is not None
        assert CITY_OF[row["center_id"]] == s["city"]
    assert result.all_feasible


@ALL_STRATEGIES
def test_city_without_centers(strategy):
    students = STUDENTS + [student("S9", "Indore", 22.72, 75.86)]
    result = allocate_all(strategy, students, CENTERS)
    row = result.rows[-1]
    assert row["center_id"] is None and row["reason"] == NO_CENTERS
    assert not result.all_feasible


@ALL_STRATEGIES
def test_city_over_capacity(strategy):
    centers = [center("C1", "Pune", 18.52, 73.85, 1), center("C2", "Pune", 18.55, 73.80, 2)]
    students = [student(f"S{i}", "Pune", 18.50 + i / 100, 73.84) for i in range(5)]
    result = allocate_all(strategy, students, centers)
    reasons = [r["reason"] for r in result.rows]
    assert reasons.count(OVER_CAPACITY) == 2
    assert reasons.count(None) == 3
    assert not result.all_feasible
    assert result.cities == [{"city": "pune", "students": 5, "centers": 2, "seats": 3, "feasible": False}]


def test_city_names_match_ignoring_case_and_spaces():
    result = allocate_all("greedy", [student("S1", "Delhi ", 28.61, 77.21)],
                          [center("C1", " delhi", 28.60, 77.20, 1)])
    assert result.rows[0]["center_id"] == "C1"


@ALL_STRATEGIES
def test_ids_and_load_map_back_to_inputs(strategy):
    result = allocate_all(strategy, STUDENTS, CENTERS, seed=2)
    load = result.metrics["per_center_load"]
    assert [x["center_id"] for x in load] == [c["id"] for c in CENTERS]
    assert [x["capacity"] for x in load] == [c["capacity"] for c in CENTERS]
    for x in load:
        expected = sum(r["center_id"] == x["center_id"] for r in result.rows)
        assert x["assigned"] == expected
        assert x["city"] == CITY_OF[x["center_id"]].lower()


@ALL_STRATEGIES
def test_metrics_match_rows(strategy):
    students = STUDENTS + [student("S9", "Indore", 22.72, 75.86)]
    result = allocate_all(strategy, students, CENTERS)
    m = result.metrics
    assert m["assigned"] + m["unassigned"] == len(students)
    assert m["total_km"] == pytest.approx(sum(r["distance_km"] or 0 for r in result.rows))


def test_size_guard_names_the_city(monkeypatch):
    tiny = functools.partial(strategies.min_total_allocate, max_cells=2)
    monkeypatch.setitem(strategies.STRATEGIES, "min_total", tiny)
    with pytest.raises(ProblemTooLargeError, match="delhi"):
        allocate_all("min_total", STUDENTS, CENTERS)


@ALL_STRATEGIES
def test_output_is_json_safe(strategy):
    result = allocate_all(strategy, STUDENTS, CENTERS, seed=3)
    json.dumps(result.rows)
    json.dumps(result.metrics)
    json.dumps(result.cities)
