"""CSV import for centers and students: validate every row, then save all-or-nothing.

Validation is pure (no database) and collects every error. Saving replaces the
whole table in one transaction, and only happens when there are no errors.
"""

import csv
import io
import math
from dataclasses import dataclass, field

from sqlalchemy import delete, insert

from app.allocation.citywise import city_key
from app.geo import LAT_RANGE, LNG_RANGE
from app.models import (
    ADDRESS_MAX,
    CITY_MAX,
    ID_MAX,
    NAME_MAX,
    Allocation,
    AllocationRun,
    Center,
    Student,
)
from app.services import geocoding

CENTER_COLUMNS = ["center_code", "name", "city", "address", "capacity", "lat", "lng"]
STUDENT_COLUMNS = ["student_id", "name", "city", "address", "lat", "lng"]
MAX_CAPACITY = 100_000  # far above any real exam center; keeps values inside a database integer

def _lookup_message(status, geocoder):
    """Row error text for a geocoding result that didn't give usable coordinates."""
    if status == geocoding.CAP_REACHED:
        limit = getattr(geocoder, "max_lookups", None)
        limit_text = f" (limit {limit})" if limit is not None else ""
        return (f"too many addresses to geocode in one upload{limit_text}; "
                "upload again to continue, or supply lat/lng")
    return {
        geocoding.NOT_FOUND: "address could not be located; supply lat/lng",
        geocoding.APPROXIMATE: "address only matched a city or area, not a precise location; supply lat/lng",
        geocoding.ERROR: "address lookup failed (network or service error); try again later or supply lat/lng",
        geocoding.TIME_LIMIT: "address lookup time limit reached; supply lat/lng",
    }.get(status, "address could not be located; supply lat/lng")


@dataclass
class RowError:
    row: int | None  # spreadsheet row (header = 1); None = problem with the whole file
    column: str | None
    message: str


@dataclass
class ImportReport:
    ok: bool
    total_rows: int
    imported: int
    errors: list = field(default_factory=list)
    geocoded: int = 0  # addresses resolved over the network in this upload
    cache_hits: int = 0  # addresses answered from the geocode cache


# --- reading -----------------------------------------------------------------

def _read_records(data, columns):
    """Parse CSV bytes into (row_number, {column: value}) records.

    Returns (records, errors, total_rows). A file-level problem returns no records.
    """
    try:
        text = data.decode("utf-8-sig")  # -sig: accept Excel's byte-order mark
    except UnicodeDecodeError:
        return [], [RowError(None, None, "file is not UTF-8 text")], 0

    # csv.reader, not DictReader: DictReader hides duplicate headers and short rows.
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header is None or not any(h.strip() for h in header):
        return [], [RowError(None, None, "file is empty (no header row)")], 0

    if any("\x00" in h for h in header):
        return [], [RowError(None, None, "header contains a null character")], 0
    header = [h.strip().lower() for h in header]
    duplicates = sorted({h for h in header if header.count(h) > 1})
    if duplicates:
        return [], [RowError(None, None, f"duplicate column(s) in header: {', '.join(duplicates)}")], 0
    missing = [c for c in columns if c not in header]
    if missing:
        return [], [RowError(None, None, f"missing column(s): {', '.join(missing)}")], 0

    records, errors = [], []
    row_number = 1  # counts CSV records, not file lines (a quoted cell may contain line breaks)
    while True:
        try:
            cells = next(reader)
        except StopIteration:
            break
        except csv.Error:
            # e.g. a cell over the csv module's size limit: the rest of the file can't be read reliably
            return [], [RowError(row_number + 1, None, "row could not be read (a cell is far too long or badly quoted)")], 0
        row_number += 1
        if not any(c.strip() for c in cells):
            continue  # blank row: skipped, but still counted so later row numbers stay right
        if len(cells) != len(header):
            errors.append(RowError(row_number, None,
                                   f"row {row_number} has the wrong number of columns "
                                   f"(expected {len(header)}, got {len(cells)})"))
            continue
        if any("\x00" in c for c in cells):
            errors.append(RowError(row_number, None, "row contains a null character"))
            continue
        records.append((row_number, {h: c.strip() for h, c in zip(header, cells)}))

    total_rows = len(records) + len(errors)
    if total_rows == 0:
        return [], [RowError(None, None, "no data rows")], 0
    return records, errors, total_rows


# --- field checks ------------------------------------------------------------

def _text(rec, column, max_len, row, errors):
    value = rec[column]
    if not value:
        errors.append(RowError(row, column, "required"))
        return None
    if len(value) > max_len:
        errors.append(RowError(row, column, f"too long (max {max_len} characters)"))
        return None
    return value


def _coordinate(value, column, valid_range, row, errors):
    try:
        number = float(value)
    except ValueError:
        errors.append(RowError(row, column, f"not a number: {value[:20]!r}"))
        return None
    if not math.isfinite(number):  # float() accepts "nan" and "inf"
        errors.append(RowError(row, column, f"not a number: {value[:20]!r}"))
        return None
    if not valid_range[0] <= number <= valid_range[1]:
        errors.append(RowError(row, column,
                               f"{number} is outside India ({valid_range[0]} to {valid_range[1]})"))
        return None
    return number


def _coordinates(rec, address, city, row, errors, geocoder, can_lookup=True):
    """Return (lat, lng) from the CSV, or from the geocoder when both are blank.

    can_lookup=False (the row already has an error) skips the geocoder, so a row
    that will be rejected anyway doesn't spend one of the upload's lookups.
    """
    lat_text, lng_text = rec["lat"], rec["lng"]
    if lat_text and lng_text:
        lat = _coordinate(lat_text, "lat", LAT_RANGE, row, errors)
        lng = _coordinate(lng_text, "lng", LNG_RANGE, row, errors)
        return (lat, lng) if lat is not None and lng is not None else None
    if lat_text or lng_text:
        errors.append(RowError(row, "lat" if not lat_text else "lng",
                               "lat and lng must both be filled or both be empty"))
        return None
    if geocoder is None:
        errors.append(RowError(row, "lat", "lat and lng are required (address lookup not enabled)"))
        return None
    if not can_lookup or address is None or city is None:
        return None  # the row is already rejected for another reason
    result = geocoder(address, city)
    if result.status != geocoding.OK:
        errors.append(RowError(row, "address", _lookup_message(result.status, geocoder)))
        return None
    return result.lat, result.lng


def _check_duplicate(value, column, row, seen, errors):
    key = value.lower()  # IDs are compared ignoring case
    if key in seen:
        errors.append(RowError(row, column, f"duplicate of row {seen[key]}"))
    else:
        seen[key] = row


def _sorted(errors):
    return sorted(errors, key=lambda e: (e.row or 0, e.column or ""))


# --- validation (pure) -------------------------------------------------------

def validate_centers_csv(data, geocoder=None):
    """Return (rows ready to insert, errors, total data rows)."""
    records, errors, total = _read_records(data, CENTER_COLUMNS)
    rows, seen = [], {}
    for row, rec in records:
        before = len(errors)
        code = _text(rec, "center_code", ID_MAX, row, errors)
        if code is not None:
            _check_duplicate(code, "center_code", row, seen, errors)
        name = _text(rec, "name", NAME_MAX, row, errors)
        city = _text(rec, "city", CITY_MAX, row, errors)
        address = _text(rec, "address", ADDRESS_MAX, row, errors)

        capacity = None
        cap_text = rec["capacity"]
        if not cap_text:
            errors.append(RowError(row, "capacity", "required"))
        elif not (cap_text.isascii() and cap_text.isdigit()):
            errors.append(RowError(row, "capacity", f"must be a whole number above 0, got {cap_text[:20]!r}"))
        elif len(cap_text.lstrip("0")) > 6 or int(cap_text) > MAX_CAPACITY:  # length first: int() refuses huge digit strings
            errors.append(RowError(row, "capacity", f"must be at most {MAX_CAPACITY:,}"))
        elif int(cap_text) <= 0:
            errors.append(RowError(row, "capacity", f"must be a whole number above 0, got {cap_text[:20]!r}"))
        else:
            capacity = int(cap_text)

        coords = _coordinates(rec, address, city, row, errors, geocoder, can_lookup=len(errors) == before)
        if len(errors) == before:
            rows.append({"center_code": code, "name": name, "city": city, "city_key": city_key(city),
                         "address": address, "capacity": capacity, "lat": coords[0], "lng": coords[1]})
    return rows, _sorted(errors), total


def validate_students_csv(data, geocoder=None):
    """Return (rows ready to insert, errors, total data rows)."""
    records, errors, total = _read_records(data, STUDENT_COLUMNS)
    rows, seen = [], {}
    for row, rec in records:
        before = len(errors)
        sid = _text(rec, "student_id", ID_MAX, row, errors)
        if sid is not None:
            _check_duplicate(sid, "student_id", row, seen, errors)
        name = _text(rec, "name", NAME_MAX, row, errors)
        city = _text(rec, "city", CITY_MAX, row, errors)
        address = _text(rec, "address", ADDRESS_MAX, row, errors)
        coords = _coordinates(rec, address, city, row, errors, geocoder, can_lookup=len(errors) == before)
        if len(errors) == before:
            rows.append({"external_id": sid, "name": name, "city": city, "city_key": city_key(city),
                         "address": address, "lat": coords[0], "lng": coords[1]})
    return rows, _sorted(errors), total


# --- saving (all-or-nothing) -------------------------------------------------

def _insert_rows(session, model, rows):
    session.execute(insert(model), rows)


def _replace_table(session, model, rows):
    """Delete old runs and the table's rows, insert the new rows, in one transaction."""
    try:
        session.execute(delete(Allocation))
        session.execute(delete(AllocationRun))
        session.execute(delete(model))
        _insert_rows(session, model, rows)
        session.commit()
    except Exception:
        session.rollback()  # leaves the table exactly as it was
        raise


def _import(session, data, validate, model, geocoder):
    rows, errors, total = validate(data, geocoder)
    stats = getattr(geocoder, "stats", {})
    counts = {"geocoded": stats.get("geocoded", 0), "cache_hits": stats.get("cache_hits", 0)}
    if errors:
        # Nothing imported. (Successful lookups are already cached by the geocoder's own sessions.)
        return ImportReport(ok=False, total_rows=total, imported=0, errors=errors, **counts)
    _replace_table(session, model, rows)
    return ImportReport(ok=True, total_rows=total, imported=len(rows), errors=[], **counts)


def import_centers(session, data, geocoder=None):
    return _import(session, data, validate_centers_csv, Center, geocoder)


def import_students(session, data, geocoder=None):
    return _import(session, data, validate_students_csv, Student, geocoder)
