import csv
import io
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.db import make_session_factory
from app.models import NAME_MAX, Allocation, AllocationRun, Center, GeocodeCache, Student
from app.services import csv_import
from app.services.csv_import import (
    CENTER_COLUMNS,
    STUDENT_COLUMNS,
    import_centers,
    import_students,
    validate_centers_csv,
    validate_students_csv,
)
from app.services.geocoding import Geocoder
from scripts import generate_data

SAMPLE = Path(__file__).resolve().parents[2] / "sample_data"


def csv_bytes(header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def center_row(code="DEL-C01", name="Center 1", city="Delhi", address="Addr 1",
               capacity="10", lat="28.6", lng="77.2"):
    return [code, name, city, address, capacity, lat, lng]


def student_row(sid="S00001", name="Student 1", city="Delhi", address="Addr 1", lat="28.61", lng="77.21"):
    return [sid, name, city, address, lat, lng]


def centers_csv(*rows):
    return csv_bytes(CENTER_COLUMNS, rows or [center_row()])


def students_csv(*rows):
    return csv_bytes(STUDENT_COLUMNS, rows or [student_row()])


def errors_at(errors, row, column):
    return [e for e in errors if e.row == row and e.column == column]


# --- format agreement ----------------------------------------------------------

def test_columns_and_box_match_the_generator():
    assert CENTER_COLUMNS == generate_data.CENTER_FIELDS
    assert STUDENT_COLUMNS == generate_data.STUDENT_FIELDS
    assert csv_import.LAT_RANGE == generate_data.LAT_RANGE
    assert csv_import.LNG_RANGE == generate_data.LNG_RANGE


def test_sample_files_validate():
    for path, validate in [(SAMPLE / "centers.csv", validate_centers_csv),
                           (SAMPLE / "students.csv", validate_students_csv)]:
        data = path.read_bytes()
        rows, errors, total = validate(data)
        assert errors == []
        assert len(rows) == total == len(data.decode().strip().splitlines()) - 1


# --- file-level problems -------------------------------------------------------

def test_header_with_bom_case_and_spaces_accepted():
    header = ["﻿Center_Code", " NAME ", "City", "address", "Capacity", "LAT", " lng"]
    data = csv_bytes(header, [center_row()]).replace(b"\xef\xbb\xbf", b"")
    data = b"\xef\xbb\xbf" + data
    rows, errors, _ = validate_centers_csv(data)
    assert errors == [] and len(rows) == 1


def test_missing_column():
    data = csv_bytes([c for c in CENTER_COLUMNS if c != "capacity"], [center_row()[:4] + ["28.6", "77.2"]])
    _, errors, _ = validate_centers_csv(data)
    assert len(errors) == 1 and errors[0].row is None and "capacity" in errors[0].message


def test_duplicate_column_names_rejected():
    header = STUDENT_COLUMNS + [" Name"]
    _, errors, _ = validate_students_csv(csv_bytes(header, [student_row() + ["Other"]]))
    assert len(errors) == 1 and errors[0].row is None
    assert "duplicate column" in errors[0].message and "name" in errors[0].message


@pytest.mark.parametrize("data, text", [
    (b"", "empty"),
    (",".join(CENTER_COLUMNS).encode(), "no data rows"),
    ("center_code,name\n\xe9".encode("latin-1"), "not UTF-8"),
])
def test_empty_header_only_and_bad_encoding(data, text):
    _, errors, _ = validate_centers_csv(data)
    assert len(errors) == 1 and errors[0].row is None and text in errors[0].message


# --- row structure -------------------------------------------------------------

def test_wrong_number_of_columns_reported_not_crashing():
    data = centers_csv(
        center_row(code="A"),
        center_row(code="B")[:5],          # too few cells -> row 3
        center_row(code="C") + ["extra"],  # too many cells -> row 4
        center_row(code="D", capacity="0"),  # an ordinary error still reported -> row 5
    )
    rows, errors, total = validate_centers_csv(data)
    assert total == 4
    assert [e.row for e in errors] == [3, 4, 5]
    assert "row 3 has the wrong number of columns (expected 7, got 5)" in errors[0].message
    assert "row 4 has the wrong number of columns (expected 7, got 8)" in errors[1].message
    assert errors[2].column == "capacity"


def test_line_break_inside_quoted_cell_keeps_row_numbers():
    data = centers_csv(
        center_row(code="A", address="Line one\nLine two"),
        center_row(code="B", capacity="abc"),
    )
    rows, errors, _ = validate_centers_csv(data)
    assert len(errors) == 1 and errors[0].row == 3  # file line 4, spreadsheet row 3
    assert errors[0].column == "capacity"


def test_blank_rows_skipped_but_counted():
    data = centers_csv(center_row(code="A"), ["", "", "", "", "", "", ""], center_row(code="B", name=""))
    _, errors, _ = validate_centers_csv(data)
    assert len(errors) == 1 and errors[0].row == 4 and errors[0].column == "name"


# --- field values --------------------------------------------------------------

@pytest.mark.parametrize("kwargs, column", [
    ({"name": ""}, "name"),
    ({"name": "x" * (NAME_MAX + 1)}, "name"),
    ({"capacity": "abc"}, "capacity"),
    ({"capacity": "0"}, "capacity"),
    ({"capacity": "-3"}, "capacity"),
    ({"capacity": "2.5"}, "capacity"),
    ({"lng": ""}, "lng"),
    ({"lat": ""}, "lat"),
    ({"lat": "north"}, "lat"),
    ({"lat": "nan"}, "lat"),
    ({"lat": "inf"}, "lat"),
    ({"lat": "51.5", "lng": "-0.12"}, "lat"),  # London: outside India
])
def test_bad_center_values(kwargs, column):
    rows, errors, _ = validate_centers_csv(centers_csv(center_row(**kwargs)))
    assert rows == []
    assert errors_at(errors, 2, column), errors


def test_missing_coordinates_without_geocoder():
    _, errors, _ = validate_students_csv(students_csv(student_row(lat="", lng="")))
    assert len(errors) == 1 and "lat and lng are required" in errors[0].message


@pytest.mark.parametrize("second_id", ["S00001", "s00001"])
def test_duplicate_ids_ignoring_case(second_id):
    data = students_csv(student_row(sid="S00001"), student_row(sid=second_id))
    _, errors, _ = validate_students_csv(data)
    assert len(errors) == 1
    assert errors[0].row == 3 and errors[0].column == "student_id"
    assert errors[0].message == "duplicate of row 2"


def test_every_error_listed_and_sorted():
    data = centers_csv(
        center_row(code="A", capacity="0"),
        center_row(code="B"),
        center_row(code="C", name="", lat="99"),
        center_row(code="A"),
    )
    _, errors, _ = validate_centers_csv(data)
    assert [(e.row, e.column) for e in errors] == [(2, "capacity"), (4, "lat"), (4, "name"), (5, "center_code")]


def test_values_trimmed_and_city_key_normalised():
    rows, errors, _ = validate_centers_csv(centers_csv(center_row(code=" DEL-C01 ", city="  New Delhi ")))
    assert errors == []
    assert rows[0]["center_code"] == "DEL-C01"
    assert rows[0]["city"] == "New Delhi" and rows[0]["city_key"] == "new delhi"
    assert rows[0]["capacity"] == 10 and rows[0]["lat"] == 28.6


# --- saving --------------------------------------------------------------------

def codes(session):
    return sorted(session.scalars(select(Center.center_code)))


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_import_saves_rows(session):
    report = import_centers(session, centers_csv(center_row(code="A", city=" Delhi "), center_row(code="B")))
    assert report.ok and report.imported == 2 and report.total_rows == 2
    center = session.scalar(select(Center).where(Center.center_code == "A"))
    assert center.city == "Delhi" and center.city_key == "delhi" and center.capacity == 10


def test_sample_files_import(session):
    assert import_centers(session, (SAMPLE / "centers.csv").read_bytes()).ok
    assert import_students(session, (SAMPLE / "students.csv").read_bytes()).ok
    assert count(session, Center) > 0 and count(session, Student) > 0


def test_one_bad_row_imports_nothing(session):
    import_centers(session, centers_csv(center_row(code="OLD-1"), center_row(code="OLD-2")))
    report = import_centers(session, centers_csv(center_row(code="NEW-1"), center_row(code="NEW-2", capacity="0")))
    assert not report.ok and report.imported == 0
    assert errors_at(report.errors, 3, "capacity")
    assert codes(session) == ["OLD-1", "OLD-2"]


def test_reupload_replaces_table(session):
    import_centers(session, centers_csv(center_row(code="OLD-1")))
    import_centers(session, centers_csv(center_row(code="NEW-1"), center_row(code="NEW-2")))
    assert codes(session) == ["NEW-1", "NEW-2"]


def add_run_with_allocation(session):
    run = AllocationRun(strategy="greedy", status="done")
    session.add(run)
    session.flush()
    student = session.scalars(select(Student)).first()
    center = session.scalars(select(Center)).first()
    session.add(Allocation(run_id=run.id, student_id=student.id, center_id=center.id, distance_km=1.0))
    session.commit()


@pytest.mark.parametrize("upload", ["centers", "students"])
def test_upload_clears_old_runs(session, upload):
    import_centers(session, centers_csv())
    import_students(session, students_csv())
    add_run_with_allocation(session)
    if upload == "centers":
        assert import_centers(session, centers_csv(center_row(code="X"))).ok
    else:
        assert import_students(session, students_csv(student_row(sid="X"))).ok
    assert count(session, AllocationRun) == 0 and count(session, Allocation) == 0


def test_uploads_leave_the_other_table_alone(session):
    import_centers(session, centers_csv())
    import_students(session, students_csv(student_row(sid="S1"), student_row(sid="S2")))
    import_centers(session, centers_csv(center_row(code="X")))
    assert count(session, Student) == 2
    import_students(session, students_csv(student_row(sid="S3")))
    assert codes(session) == ["X"]


def test_failure_during_insert_rolls_back(session, monkeypatch):
    import_centers(session, centers_csv(center_row(code="OLD-1")))

    def boom(*args, **kwargs):
        raise RuntimeError("simulated database failure")

    monkeypatch.setattr(csv_import, "_insert_rows", boom)
    with pytest.raises(RuntimeError):
        import_centers(session, centers_csv(center_row(code="NEW-1")))
    assert codes(session) == ["OLD-1"]


# --- geocoding rows without coordinates (mocked HTTP, no network) ---------------

def mock_geocoder(engine, handler, max_lookups=20):
    calls = []

    def transport(request):
        calls.append(request.url.params["q"])
        return handler(request)

    geo = Geocoder(make_session_factory(engine), client=httpx.Client(transport=httpx.MockTransport(transport)),
                   user_agent="seatwise-test/1", max_lookups=max_lookups, sleep=lambda s: None)
    return geo, calls


def found_unless_unknown(request):
    if "Unknown" in request.url.params["q"]:
        return httpx.Response(200, json=[])
    return httpx.Response(200, json=[{"lat": "28.63", "lon": "77.22", "addresstype": "road"}])


def no_coords(sid, address):
    return student_row(sid=sid, address=address, lat="", lng="")


def cache_rows(engine):
    with make_session_factory(engine)() as s:
        return s.scalar(select(func.count()).select_from(GeocodeCache))


def test_rows_without_coordinates_are_geocoded(session, engine):
    geo, calls = mock_geocoder(engine, found_unless_unknown)
    report = import_students(session, students_csv(no_coords("S1", "1 Janpath"), student_row(sid="S2")), geo)
    assert report.ok and report.imported == 2 and report.geocoded == 1
    s1 = session.scalar(select(Student).where(Student.external_id == "S1"))
    assert s1.lat == pytest.approx(28.63) and s1.lng == pytest.approx(77.22)
    assert len(calls) == 1  # the row with coordinates needed no lookup


def test_unlocatable_address_rejects_file_but_keeps_found_ones_cached(session, engine):
    data = students_csv(no_coords("S1", "1 Janpath"), no_coords("S2", "Unknown Lane"))
    geo, _ = mock_geocoder(engine, found_unless_unknown)
    report = import_students(session, data, geo)
    assert not report.ok and report.imported == 0
    assert [(e.row, e.column) for e in report.errors] == [(3, "address")]
    assert "could not be located" in report.errors[0].message
    assert count(session, Student) == 0

    fixed = students_csv(no_coords("S1", "1 Janpath"), student_row(sid="S2"))
    geo2, calls2 = mock_geocoder(engine, found_unless_unknown)
    report2 = import_students(session, fixed, geo2)
    assert report2.ok and calls2 == [] and report2.cache_hits == 1


def test_network_error_row_message_and_not_cached(session, engine):
    def down(request):
        raise httpx.ConnectError("down", request=request)

    geo, _ = mock_geocoder(engine, down)
    report = import_students(session, students_csv(no_coords("S1", "1 Janpath")), geo)
    assert not report.ok and "try again later" in report.errors[0].message
    assert cache_rows(engine) == 0


def test_cap_message_on_rows_over_the_limit(session, engine):
    geo, calls = mock_geocoder(engine, found_unless_unknown, max_lookups=2)
    data = students_csv(*[no_coords(f"S{i}", f"{i} Janpath") for i in range(4)])
    report = import_students(session, data, geo)
    assert len(calls) == 2
    assert [e.row for e in report.errors] == [4, 5]
    assert all("(limit 2)" in e.message and "upload again to continue" in e.message for e in report.errors)
    assert cache_rows(engine) == 2  # a re-upload continues from here


def test_invalid_row_skips_lookup(session, engine):
    geo, calls = mock_geocoder(engine, found_unless_unknown)
    report = import_students(session, students_csv(student_row(sid="S1", name="", lat="", lng="")), geo)
    assert not report.ok and calls == []
    assert [e.column for e in report.errors] == ["name"]


def test_duplicate_id_skips_lookup(session, engine):
    geo, calls = mock_geocoder(engine, found_unless_unknown)
    data = students_csv(no_coords("S1", "1 Janpath"), no_coords("s1", "2 Janpath"))
    report = import_students(session, data, geo)
    assert calls == ["1 Janpath, Delhi, India"]  # only the first row was looked up
    assert [(e.row, e.column, e.message) for e in report.errors] == [(3, "student_id", "duplicate of row 2")]


# --- hostile or broken files: a clear error, never a crash ----------------------

@pytest.mark.parametrize("capacity", ["100001", "3000000000", "9" * 5000])
def test_capacity_too_large(capacity):
    rows, errors, _ = validate_centers_csv(centers_csv(center_row(capacity=capacity)))
    assert rows == [] and errors_at(errors, 2, "capacity")
    assert len(errors[0].message) < 100  # the huge value isn't echoed back


def test_capacity_at_limit_and_leading_zeros_accepted():
    rows, errors, _ = validate_centers_csv(centers_csv(center_row(capacity="100000"),
                                                        center_row(code="DEL-C02", capacity="0007")))
    assert errors == [] and [r["capacity"] for r in rows] == [100000, 7]


def test_oversized_cell_reported_not_crashing():
    data = centers_csv(center_row(), center_row(code="DEL-C02", address="x" * 200_000))
    rows, errors, _ = validate_centers_csv(data)
    assert rows == [] and errors[0].row == 3 and "could not be read" in errors[0].message


def test_null_character_rejected():
    rows, errors, _ = validate_students_csv(students_csv(student_row(name="Stu\x00dent")))
    assert rows == [] and errors_at(errors, 2, None)
    rows, errors, _ = validate_students_csv(b"student_id\x00,name,city,address,lat,lng\nS1,a,b,c,28.6,77.2\n")
    assert rows == [] and errors[0].row is None
