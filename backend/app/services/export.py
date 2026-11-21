"""CSV export of one allocation run (one row per student)."""

import csv
import io

from sqlalchemy import select

from app.models import Allocation, Center, Student

EXPORT_COLUMNS = ["student_id", "student_name", "city", "center_code", "center_name",
                  "center_address", "distance_km", "status", "reason"]

# Spreadsheet apps run cells that start with these as formulas ("CSV injection").
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe_cell(value):
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def export_run_csv(session, run):
    rows = session.execute(
        select(Student, Center, Allocation)
        .join(Allocation, Allocation.student_id == Student.id)
        .outerjoin(Center, Allocation.center_id == Center.id)
        .where(Allocation.run_id == run.id)
        .order_by(Student.external_id)
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPORT_COLUMNS)
    for student, center, allocation in rows:
        assigned = center is not None
        writer.writerow([_safe_cell(v) for v in [
            student.external_id, student.name, student.city,
            center.center_code if assigned else "",
            center.name if assigned else "",
            center.address if assigned else "",
            f"{allocation.distance_km:.3f}" if assigned else "",
            "assigned" if assigned else "unassigned",
            allocation.reason or "",
        ]])
    return buf.getvalue()
