import json

import pytest

from app.allocation.metrics import compute_metrics
from app.allocation.strategies import allocate


def test_known_assignment():
    m = compute_metrics(
        assignment=[0, 1, None, 0],
        distances_km=[2.0, 4.0, None, 6.0],
        capacities=[2, 3],
        runtime_ms=1.5,
    )
    assert m["assigned"] == 3
    assert m["unassigned"] == 1
    assert m["total_km"] == pytest.approx(12.0)
    assert m["avg_km"] == pytest.approx(4.0)
    assert m["max_km"] == pytest.approx(6.0)
    assert m["per_center_load"] == [
        {"center_index": 0, "assigned": 2, "capacity": 2},
        {"center_index": 1, "assigned": 1, "capacity": 3},
    ]
    assert m["runtime_ms"] == 1.5


def test_nobody_assigned():
    m = compute_metrics([None, None], [None, None], [0])
    assert m["assigned"] == 0
    assert m["unassigned"] == 2
    assert m["total_km"] == 0
    assert m["avg_km"] is None
    assert m["max_km"] is None


def test_metrics_are_json_safe():
    # A real scipy run, so any leaked numpy types would make json.dumps fail.
    students = [(28.60, 77.20), (28.61, 77.21), (28.70, 77.10)]
    centers = [(28.62, 77.22), (28.68, 77.12)]
    caps = [1, 1]
    r = allocate("min_total", students, centers, caps)
    text = json.dumps(compute_metrics(r.assignment, r.distances_km, caps, r.runtime_ms))
    assert '"assigned": 2' in text
