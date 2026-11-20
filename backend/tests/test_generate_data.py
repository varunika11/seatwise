import csv
import math
from collections import Counter, defaultdict

import pytest

from scripts.generate_data import (
    CENTER_FIELDS,
    LAT_RANGE,
    LNG_RANGE,
    STUDENT_FIELDS,
    city_seats,
    generate_dataset,
    main,
    write_csv,
)


def students_per_city(students):
    return Counter(s["city"] for s in students)


def seats_per_city(centers):
    seats = defaultdict(int)
    for c in centers:
        seats[c["city"]] += c["capacity"]
    return seats


def test_exact_counts():
    centers, students = generate_dataset(students=700, cities=4, centers_per_city=6, seed=1)
    assert len(students) == 700
    assert len(centers) == 4 * 6
    assert len(students_per_city(students)) == 4


@pytest.mark.parametrize("n_students, n_cities", [(5, 5), (6, 5), (500, 10)])
def test_no_city_has_zero_students(n_students, n_cities):
    _, students = generate_dataset(students=n_students, cities=n_cities, seed=3)
    counts = students_per_city(students)
    assert len(counts) == n_cities
    assert all(v >= 1 for v in counts.values())


@pytest.mark.parametrize("kwargs", [
    {"students": 300, "capacity_ratio": 0.01},
    {"students": 5, "cities": 5},
    {"students": 2000},
])
def test_every_capacity_at_least_one(kwargs):
    centers, _ = generate_dataset(seed=4, **kwargs)
    assert all(type(c["capacity"]) is int and c["capacity"] >= 1 for c in centers)


@pytest.mark.parametrize("ratio", [0.5, 1.0, 1.15, 3.0])
def test_city_seats_follow_formula(ratio):
    centers, students = generate_dataset(students=600, cities=3, centers_per_city=5,
                                         capacity_ratio=ratio, seed=5)
    seats = seats_per_city(centers)
    for city, n in students_per_city(students).items():
        assert seats[city] == max(math.ceil(n * ratio), 5) == city_seats(n, ratio, 5)


def test_too_few_students_raises():
    with pytest.raises(ValueError, match="at least one student per city"):
        generate_dataset(students=3, cities=5)


def test_cli_too_few_students_exits_nonzero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--students", "3", "--cities", "5", "--out-dir", "unused"])
    assert exc.value.code != 0
    assert "at least one student per city" in capsys.readouterr().err


@pytest.mark.parametrize("kwargs", [
    {"cities": 0}, {"cities": 11}, {"centers_per_city": 0}, {"capacity_ratio": 0}, {"spread_km": 0},
])
def test_bad_arguments_raise(kwargs):
    with pytest.raises(ValueError):
        generate_dataset(**kwargs)


def test_csv_headers_match_import_format(tmp_path):
    centers, students = generate_dataset(students=50, cities=2, seed=6)
    write_csv(centers, tmp_path / "centers.csv", CENTER_FIELDS)
    write_csv(students, tmp_path / "students.csv", STUDENT_FIELDS)
    for name, fields, count in [("centers.csv", CENTER_FIELDS, len(centers)),
                                ("students.csv", STUDENT_FIELDS, 50)]:
        with (tmp_path / name).open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert reader.fieldnames == fields
        assert len(rows) == count
        assert all(row["lat"] and row["lng"] for row in rows)
    assert CENTER_FIELDS == ["center_code", "name", "city", "address", "capacity", "lat", "lng"]
    assert STUDENT_FIELDS == ["student_id", "name", "city", "address", "lat", "lng"]


def test_cli_writes_files(tmp_path):
    assert main(["--students", "40", "--cities", "2", "--out-dir", str(tmp_path)]) == 0
    assert (tmp_path / "centers.csv").exists() and (tmp_path / "students.csv").exists()


def test_coordinates_inside_india_and_ids_unique():
    centers, students = generate_dataset(students=1000, cities=10, spread_km=50, seed=7)
    for row in centers + students:
        assert LAT_RANGE[0] <= row["lat"] <= LAT_RANGE[1]
        assert LNG_RANGE[0] <= row["lng"] <= LNG_RANGE[1]
    assert len({c["center_code"] for c in centers}) == len(centers)
    assert len({s["student_id"] for s in students}) == len(students)


def test_same_seed_same_data_different_seed_differs():
    assert generate_dataset(students=100, seed=8) == generate_dataset(students=100, seed=8)
    assert generate_dataset(students=100, seed=8) != generate_dataset(students=100, seed=9)


def test_ratio_below_one_gives_infeasible_city():
    centers, students = generate_dataset(students=500, cities=3, capacity_ratio=0.8, seed=10)
    seats = seats_per_city(centers)
    assert any(seats[city] < n for city, n in students_per_city(students).items())
