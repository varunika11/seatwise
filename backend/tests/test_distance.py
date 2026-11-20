import numpy as np
import pytest

from app.allocation.distance import distance_matrix_km, haversine_km

DELHI = (28.6139, 77.2090)
MUMBAI = (19.0760, 72.8777)


def test_same_point_is_zero():
    assert haversine_km(*DELHI, *DELHI) == pytest.approx(0.0, abs=1e-9)


def test_one_degree_longitude_on_equator():
    assert haversine_km(0, 0, 0, 1) == pytest.approx(111.19, rel=1e-3)


def test_delhi_to_mumbai():
    assert haversine_km(*DELHI, *MUMBAI) == pytest.approx(1150, abs=15)


def test_symmetric():
    assert haversine_km(*DELHI, *MUMBAI) == pytest.approx(haversine_km(*MUMBAI, *DELHI))


def test_matrix_matches_scalar():
    students = [DELHI, MUMBAI, (12.9716, 77.5946)]
    centers = [(13.0827, 80.2707), (22.5726, 88.3639)]
    m = distance_matrix_km(students, centers)
    assert m.shape == (3, 2)
    for i, s in enumerate(students):
        for j, c in enumerate(centers):
            assert m[i, j] == pytest.approx(haversine_km(*s, *c))


def test_matrix_empty_inputs():
    assert distance_matrix_km([], [DELHI, MUMBAI]).shape == (0, 2)
    assert distance_matrix_km([DELHI, MUMBAI, DELHI], []).shape == (3, 0)


def test_matrix_keeps_nan():
    # NaN must reach the strategies so they can reject it with a clear error.
    m = distance_matrix_km([(np.nan, np.nan)], [DELHI])
    assert np.isnan(m[0, 0])
