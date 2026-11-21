"""Generate synthetic centers.csv and students.csv for testing and demos.

Students and centers are scattered around real Indian city centers. Capacities
are deliberately uneven, like real centers of different sizes.

Usage:
    python backend/scripts/generate_data.py --students 500 --cities 3 --seed 42 --out-dir sample_data
"""

import argparse
import csv
import math
from pathlib import Path

import numpy as np

# Real city-center coordinates (inputs, not results). Only inland cities: points are
# scattered around each center, and around a coastal city some would land in the sea.
CITIES = [
    ("Delhi", 28.6139, 77.2090),
    ("Bhopal", 23.2599, 77.4126),
    ("Bengaluru", 12.9716, 77.5946),
    ("Indore", 22.7196, 75.8577),
    ("Nagpur", 21.1458, 79.0882),
    ("Hyderabad", 17.3850, 78.4867),
    ("Pune", 18.5204, 73.8567),
    ("Jaipur", 26.9124, 75.7873),
    ("Lucknow", 26.8467, 80.9462),
    ("Ahmedabad", 23.0225, 72.5714),
]

# Same India bounding box the CSV import validates against.
LAT_RANGE = (6.0, 37.0)
LNG_RANGE = (68.0, 98.0)
KM_PER_DEGREE = 111.0

CENTER_FIELDS = ["center_code", "name", "city", "address", "capacity", "lat", "lng"]
STUDENT_FIELDS = ["student_id", "name", "city", "address", "lat", "lng"]


def _points_around(rng, lat, lng, spread_km, count):
    """`count` random (lat, lng) points, normally distributed around a city center."""
    lat_sigma = spread_km / KM_PER_DEGREE
    lng_sigma = spread_km / (KM_PER_DEGREE * math.cos(math.radians(lat)))
    lats = np.clip(rng.normal(lat, lat_sigma, count), *LAT_RANGE)
    lngs = np.clip(rng.normal(lng, lng_sigma, count), *LNG_RANGE)
    return [(round(float(a), 6), round(float(b), 6)) for a, b in zip(lats, lngs)]


def city_seats(students_in_city, capacity_ratio, centers_per_city):
    """Seats for one city. At least one per center, so every capacity is >= 1.

    For tiny cities this can be more seats than the ratio alone implies.
    """
    return max(math.ceil(students_in_city * capacity_ratio), centers_per_city)


def generate_dataset(students=2000, cities=5, centers_per_city=8, capacity_ratio=1.15,
                     spread_km=12.0, seed=42):
    """Return (centers, students) as lists of dicts with the CSV column names."""
    if not 1 <= cities <= len(CITIES):
        raise ValueError(f"cities must be between 1 and {len(CITIES)}, got {cities}")
    if centers_per_city < 1:
        raise ValueError(f"centers_per_city must be >= 1, got {centers_per_city}")
    if capacity_ratio <= 0:
        raise ValueError(f"capacity_ratio must be > 0, got {capacity_ratio}")
    if spread_km <= 0:
        raise ValueError(f"spread_km must be > 0, got {spread_km}")
    if students < cities:
        raise ValueError(
            f"need at least one student per city: got {students} students for {cities} cities"
        )

    rng = np.random.default_rng(seed)
    chosen = CITIES[:cities]

    # One student per city first, then spread the rest unevenly.
    per_city = 1 + rng.multinomial(students - cities, [1 / cities] * cities)

    center_rows, student_rows = [], []
    for (city, lat, lng), n_city in zip(chosen, per_city):
        n_city = int(n_city)
        code = city[:3].upper()

        # One seat per center first, then split the rest with random (uneven) weights.
        seats = city_seats(n_city, capacity_ratio, centers_per_city)
        weights = rng.dirichlet(np.ones(centers_per_city))
        caps = 1 + rng.multinomial(seats - centers_per_city, weights)

        for k, ((c_lat, c_lng), cap) in enumerate(
            zip(_points_around(rng, lat, lng, spread_km, centers_per_city), caps), start=1
        ):
            center_rows.append({
                "center_code": f"{code}-C{k:02d}",
                "name": f"{city} Exam Center {k}",
                "city": city,
                "address": f"Synthetic address {k}, {city}",
                "capacity": int(cap),
                "lat": c_lat,
                "lng": c_lng,
            })

        for k, (s_lat, s_lng) in enumerate(_points_around(rng, lat, lng, spread_km, n_city), start=1):
            sid = len(student_rows) + 1
            student_rows.append({
                "student_id": f"S{sid:05d}",
                "name": f"Student {sid:05d}",
                "city": city,
                "address": f"Synthetic address {k}, {city}",
                "lat": s_lat,
                "lng": s_lng,
            })

    return center_rows, student_rows


def write_csv(rows, path, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def add_dataset_args(parser):
    """Dataset options shared with compare_strategies.py."""
    parser.add_argument("--students", type=int, default=2000)
    parser.add_argument("--cities", type=int, default=5)
    parser.add_argument("--centers-per-city", type=int, default=8)
    parser.add_argument("--capacity-ratio", type=float, default=1.15,
                        help="seats per student in each city; below 1 means seats run short")
    parser.add_argument("--spread-km", type=float, default=12.0)
    parser.add_argument("--seed", type=int, default=42)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_dataset_args(parser)
    parser.add_argument("--out-dir", default="sample_data")
    args = parser.parse_args(argv)

    try:
        centers, students = generate_dataset(
            students=args.students, cities=args.cities, centers_per_city=args.centers_per_city,
            capacity_ratio=args.capacity_ratio, spread_km=args.spread_km, seed=args.seed,
        )
    except ValueError as e:
        parser.error(str(e))  # prints the message and exits with status 2

    out = Path(args.out_dir)
    write_csv(centers, out / "centers.csv", CENTER_FIELDS)
    write_csv(students, out / "students.csv", STUDENT_FIELDS)
    print(f"Wrote {len(centers)} centers to {out / 'centers.csv'}")
    print(f"Wrote {len(students)} students to {out / 'students.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
