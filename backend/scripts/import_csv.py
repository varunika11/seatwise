"""Load centers and/or students CSVs into the database, with the same rules as the upload API.

Usage:
    python backend/scripts/import_csv.py --centers sample_data/centers.csv --students sample_data/students.csv
    python backend/scripts/import_csv.py --students no_coords.csv --geocode   # look up blank lat/lng
    python backend/scripts/import_csv.py --students my_students.csv --database-url postgresql+psycopg://...

Each file replaces its whole table (and clears old allocation runs). A file with
any bad row is rejected completely and every error is printed. Exit code 1 if any
file was rejected.
"""

import argparse
import sys
from pathlib import Path

# Let `python backend/scripts/<this file>` import the `app` package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import init_db, make_engine, make_session_factory  # noqa: E402
from app.services import geocoding  # noqa: E402
from app.services.csv_import import import_centers, import_students  # noqa: E402


def print_report(label, path, report, geocoded=False):
    lookups = f" (geocoded {report.geocoded}, cache hits {report.cache_hits})" if geocoded else ""
    if report.ok:
        print(f"{label}: imported {report.imported} of {report.total_rows} rows from {path}{lookups}")
        return
    n = len(report.errors)
    print(f"{label}: REJECTED {path} - nothing imported, fix and re-upload "
          f"({n} error{'' if n == 1 else 's'}){lookups}")
    for e in report.errors:
        where = "file" if e.row is None else f"row {e.row}"
        column = f" [{e.column}]" if e.column else ""
        print(f"  {where}{column}: {e.message}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--centers", help="path to centers.csv")
    parser.add_argument("--students", help="path to students.csv")
    parser.add_argument("--database-url", help="defaults to $DATABASE_URL, then the local docker-compose database")
    parser.add_argument("--geocode", action="store_true",
                        help="look up rows without lat/lng on Nominatim (off by default; network access)")
    args = parser.parse_args(argv)
    if not args.centers and not args.students:
        parser.error("give --centers and/or --students")

    engine = make_engine(args.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)
    session = session_factory()
    all_ok = True
    try:
        for label, path, importer in [("centers", args.centers, import_centers),
                                      ("students", args.students, import_students)]:
            if not path:
                continue
            # One geocoder per file: its cap, time limit and stats are per upload.
            geocoder = geocoding.make_geocoder(session_factory) if args.geocode else None
            try:
                report = importer(session, Path(path).read_bytes(), geocoder)
            finally:
                if geocoder is not None:
                    geocoder.close()
            print_report(label, path, report, geocoded=args.geocode)
            all_ok = all_ok and report.ok
    finally:
        session.close()
        engine.dispose()
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
