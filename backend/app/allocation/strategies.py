"""Allocation strategies: assign each student to a center without exceeding capacity.

Strategies work on a distance matrix (students x centers) plus a capacity per
center, so they don't care how distance was measured. Each returns a list with
one entry per student: the center index, or None if the student is unassigned.
Only plain Python ints/floats leave this module (numpy types are not JSON-safe).
"""

import time
from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment

from app.allocation.distance import distance_matrix_km

# ~2000 x 2000 float64 cells ≈ 32 MB; keeps min_total safe on a 512 MB server.
MAX_MATRIX_CELLS = 4_000_000


class ProblemTooLargeError(ValueError):
    """The min_total cost matrix would be too big to build in memory."""


def _validate(dist, capacities):
    """Check inputs and return them as (float ndarray, list of int)."""
    dist = np.asarray(dist, dtype=float)
    if dist.ndim != 2:
        raise ValueError(f"distance matrix must be 2-D, got shape {dist.shape}")
    if dist.shape[1] != len(capacities):
        raise ValueError(
            f"distance matrix has {dist.shape[1]} centers but {len(capacities)} capacities given"
        )
    caps = []
    for c in capacities:
        if isinstance(c, bool) or not isinstance(c, (int, np.integer)) or c < 0:
            raise ValueError(f"capacities must be integers >= 0, got {c!r}")
        caps.append(int(c))
    finite = np.isfinite(dist)
    if not finite.all():
        bad_rows = np.where(~finite.all(axis=1))[0][:5].tolist()
        raise ValueError(f"distance matrix contains NaN/inf at student rows {bad_rows}")
    return dist, caps


def _seat_slots(caps, n):
    """One entry per usable seat: center j repeated min(cap_j, n) times."""
    return [j for j, cap in enumerate(caps) for _ in range(min(cap, n))]


def random_allocate(dist, capacities, seed=0):
    """Baseline only; ignores distance. Hands out seats in a random order.

    If seats are short, a random set of students is left unassigned
    (not simply the last rows of the input).
    """
    dist, caps = _validate(dist, capacities)
    n = dist.shape[0]
    pool = _seat_slots(caps, n)
    pool += [None] * max(0, n - len(pool))  # empty "seats" for students who miss out
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(pool))
    return [None if pool[k] is None else int(pool[k]) for k in order[:n]]


def greedy_allocate(dist, capacities):
    """Students in order each take their nearest center that still has a free seat.

    Never exceeds capacity, but is NOT guaranteed to minimise total distance:
    an early student can take a seat that a later student needed much more.
    """
    dist, remaining = _validate(dist, capacities)
    assignment = []
    for row in dist:
        chosen = None
        # stable sort: on a tie, the lower center index wins (deterministic)
        for j in np.argsort(row, kind="stable"):
            if remaining[j] > 0:
                remaining[j] -= 1
                chosen = int(j)
                break
        assignment.append(chosen)
    return assignment


def min_total_allocate(dist, capacities, max_cells=MAX_MATRIX_CELLS):
    """Optimal assignment: minimum total distance, never exceeding capacity.

    Trick: repeat each center once per seat ("seat-slots"), turning the problem
    into the classic one-student-per-slot assignment problem, which scipy's
    linear_sum_assignment solves exactly. If there are fewer seats than students,
    it places as many as possible (all seats) with the smallest total, which
    tends to leave out the students far from every center.
    """
    dist, caps = _validate(dist, capacities)
    n = dist.shape[0]
    if n == 0:
        return []

    # A center never needs more slots than there are students.
    slots = _seat_slots(caps, n)
    if not slots:
        return [None] * n

    cells = n * len(slots)
    if cells > max_cells:
        raise ProblemTooLargeError(
            f"{n} students x {len(slots)} seat-slots = {cells:,} cells exceeds limit of {max_cells:,}"
        )

    cost = dist[:, slots]  # column k = distance to the center owning slot k
    rows, cols = linear_sum_assignment(cost)

    assignment = [None] * n
    for r, c in zip(rows, cols):
        assignment[int(r)] = int(slots[c])
    return assignment


STRATEGIES = {
    "random": random_allocate,
    "greedy": greedy_allocate,
    "min_total": min_total_allocate,
}


@dataclass
class AllocationResult:
    assignment: list  # center index per student, None = unassigned
    distances_km: list  # km per student, None = unassigned
    runtime_ms: float


def allocate(strategy, student_coords, center_coords, capacities, seed=None):
    """Build the distance matrix, run one strategy and collect per-student distances.

    `seed` is only used by the random strategy.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}; choose from {sorted(STRATEGIES)}")
    dist = distance_matrix_km(student_coords, center_coords)

    start = time.perf_counter()
    if strategy == "random":
        assignment = random_allocate(dist, capacities, seed=0 if seed is None else seed)
    else:
        assignment = STRATEGIES[strategy](dist, capacities)
    runtime_ms = (time.perf_counter() - start) * 1000

    distances = [None if j is None else float(dist[i, j]) for i, j in enumerate(assignment)]
    return AllocationResult(assignment, distances, float(runtime_ms))
