import itertools
from collections import Counter

import numpy as np
import pytest

from app.allocation.distance import distance_matrix_km
from app.allocation.strategies import (
    STRATEGIES,
    ProblemTooLargeError,
    allocate,
    greedy_allocate,
    min_total_allocate,
    random_allocate,
)

ALL_STRATEGIES = pytest.mark.parametrize("strategy", list(STRATEGIES.values()), ids=list(STRATEGIES))


def random_city(seed, n_students, n_centers, cap_range=(5, 40)):
    """Random students and centers inside a ~40 km box around Delhi."""
    rng = np.random.default_rng(seed)
    box = lambda k: np.column_stack([rng.uniform(28.4, 28.8, k), rng.uniform(77.0, 77.4, k)])
    students, centers = box(n_students), box(n_centers)
    caps = rng.integers(cap_range[0], cap_range[1], n_centers).tolist()
    return students, centers, caps


def total(dist, assignment):
    return sum(dist[i][j] for i, j in enumerate(assignment) if j is not None)


# --- capacity and coverage ---------------------------------------------------

@ALL_STRATEGIES
def test_capacity_never_exceeded(strategy):
    students, centers, caps = random_city(0, 200, 10)
    assignment = strategy(distance_matrix_km(students, centers), caps)
    counts = Counter(j for j in assignment if j is not None)
    for j, cap in enumerate(caps):
        assert counts[j] <= cap


@ALL_STRATEGIES
def test_everyone_assigned_when_enough_seats(strategy):
    students, centers, _ = random_city(1, 100, 5)
    caps = [30] * 5  # 150 seats for 100 students
    assignment = strategy(distance_matrix_km(students, centers), caps)
    assert len(assignment) == 100
    assert all(j is not None and 0 <= j < 5 for j in assignment)


# --- greedy vs optimal -------------------------------------------------------

def test_greedy_worse_than_optimal_hand_matrix():
    # s0 is mildly closer to A; s1 sits right on A. Greedy lets s0 take A,
    # forcing s1 all the way to B. Optimal sends s0 to B instead.
    dist = [[4, 6], [0, 10]]
    caps = [1, 1]
    greedy = greedy_allocate(dist, caps)
    optimal = min_total_allocate(dist, caps)
    assert greedy == [0, 1] and total(dist, greedy) == 14
    assert optimal == [1, 0] and total(dist, optimal) == 6


def test_greedy_worse_than_optimal_real_coordinates():
    step = 0.01  # degrees of longitude on the equator (~1.1 km)
    centers = [(0, 0), (0, 10 * step)]
    students = [(0, 4 * step), (0, 0)]
    caps = [1, 1]
    greedy = allocate("greedy", students, centers, caps)
    optimal = allocate("min_total", students, centers, caps)
    assert sum(greedy.distances_km) > sum(optimal.distances_km)


@pytest.mark.parametrize("seed", range(5))
def test_min_total_never_worse_than_greedy(seed):
    students, centers, caps = random_city(seed, 150, 8)
    dist = distance_matrix_km(students, centers)
    assert total(dist, min_total_allocate(dist, caps)) <= total(dist, greedy_allocate(dist, caps)) + 1e-9


def brute_force_best_total(dist, caps):
    """Smallest total over every valid assignment placing as many students as possible."""
    n, m = dist.shape
    must_place = min(n, sum(caps))
    best = None
    for combo in itertools.product(list(range(m)) + [None], repeat=n):
        placed = [j for j in combo if j is not None]
        if len(placed) != must_place:
            continue  # otherwise "assign nobody" would win with total 0
        counts = Counter(placed)
        if any(counts[j] > caps[j] for j in range(m)):
            continue
        t = total(dist, combo)
        if best is None or t < best:
            best = t
    return must_place, best


@pytest.mark.parametrize("caps", [[2, 2, 2], [1, 1, 1], [3, 0, 1]])
@pytest.mark.parametrize("seed", range(4))
def test_min_total_matches_brute_force(seed, caps):
    students, centers, _ = random_city(seed, 5, 3)
    dist = distance_matrix_km(students, centers)
    must_place, best = brute_force_best_total(dist, caps)
    assignment = min_total_allocate(dist, caps)
    assert sum(j is not None for j in assignment) == must_place
    assert total(dist, assignment) == pytest.approx(best)


# --- infeasible and edge cases -----------------------------------------------

@ALL_STRATEGIES
def test_city_over_capacity(strategy):
    students, centers, _ = random_city(2, 5, 2)
    caps = [1, 2]
    assignment = strategy(distance_matrix_km(students, centers), caps)
    assert sum(j is not None for j in assignment) == 3
    assert assignment.count(None) == 2
    assert Counter(assignment) == Counter({0: 1, 1: 2, None: 2})


@ALL_STRATEGIES
def test_zero_capacity_center_unused(strategy):
    students, centers, _ = random_city(3, 20, 3)
    assignment = strategy(distance_matrix_km(students, centers), [0, 15, 15])
    assert 0 not in assignment


@ALL_STRATEGIES
def test_no_students(strategy):
    assert strategy(np.zeros((0, 3)), [1, 2, 3]) == []


@ALL_STRATEGIES
def test_no_centers(strategy):
    assert strategy(np.zeros((4, 0)), []) == [None] * 4


@ALL_STRATEGIES
def test_all_capacities_zero(strategy):
    assert strategy(np.ones((3, 2)), [0, 0]) == [None] * 3


def test_greedy_tie_goes_to_lower_index():
    assert greedy_allocate([[5.0, 5.0]], [1, 1]) == [0]


# --- guards and bad input ----------------------------------------------------

def test_size_guard():
    with pytest.raises(ProblemTooLargeError):
        min_total_allocate(np.ones((20, 10)), [5] * 10, max_cells=100)


@ALL_STRATEGIES
def test_shape_mismatch_rejected(strategy):
    with pytest.raises(ValueError):
        strategy(np.ones((3, 2)), [1, 1, 1])


@ALL_STRATEGIES
def test_negative_capacity_rejected(strategy):
    with pytest.raises(ValueError):
        strategy(np.ones((3, 2)), [1, -1])


@ALL_STRATEGIES
@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_non_finite_distance_rejected(strategy, bad):
    dist = np.ones((3, 2))
    dist[1, 0] = bad
    with pytest.raises(ValueError, match="NaN/inf"):
        strategy(dist, [2, 2])


def test_allocate_rejects_missing_coordinates():
    with pytest.raises(ValueError, match="NaN/inf"):
        allocate("min_total", [(np.nan, np.nan), (28.6, 77.2)], [(28.5, 77.1)], [2])


def test_allocate_rejects_unknown_strategy():
    with pytest.raises(ValueError, match="unknown strategy"):
        allocate("fastest", [(28.6, 77.2)], [(28.5, 77.1)], [1])


@ALL_STRATEGIES
def test_returns_plain_python_ints(strategy):
    students, centers, caps = random_city(4, 30, 4)
    for j in strategy(distance_matrix_km(students, centers), caps):
        assert j is None or type(j) is int


# --- random baseline ---------------------------------------------------------

def test_random_same_seed_same_result():
    students, centers, caps = random_city(5, 100, 5)
    dist = distance_matrix_km(students, centers)
    assert random_allocate(dist, caps, seed=7) == random_allocate(dist, caps, seed=7)


def test_random_different_seeds_differ():
    students, centers, caps = random_city(5, 100, 5)
    dist = distance_matrix_km(students, centers)
    results = {tuple(random_allocate(dist, caps, seed=s)) for s in range(5)}
    assert len(results) > 1


def test_random_unassigned_set_is_random_when_short():
    n, caps = 20, [3, 4]  # 7 seats for 20 students
    dist = np.ones((n, 2))
    last_rows = set(range(7, n))
    unassigned_sets = []
    for seed in range(5):
        assignment = random_allocate(dist, caps, seed=seed)
        unassigned = {i for i, j in enumerate(assignment) if j is None}
        assert len(unassigned) == n - sum(caps)
        unassigned_sets.append(unassigned)
    assert any(s != last_rows for s in unassigned_sets)


def test_greedy_beats_random_on_seeded_cities():
    # An expectation for clustered data, not a theorem: random ignores distance.
    greedy_sum = random_sum = 0.0
    for seed in range(5):
        students, centers, caps = random_city(seed, 150, 8)
        dist = distance_matrix_km(students, centers)
        greedy_sum += total(dist, greedy_allocate(dist, caps))
        random_sum += total(dist, random_allocate(dist, caps, seed=seed))
    assert greedy_sum <= random_sum
