from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy import select

from app.auth import require_admin
from app.deps import get_session
from app.models import Student
from app.routers.common import run_import
from app.schemas import ImportReportOut, StudentOut
from app.services.csv_import import import_students

router = APIRouter(prefix="/students", tags=["students"], dependencies=[Depends(require_admin)])


# Plain def (not async): see centers.upload_centers.
@router.post("/upload", response_model=ImportReportOut,
             responses={400: {"model": ImportReportOut, "description": "file rejected; nothing imported"},
                        413: {"description": "file too large"}})
def upload_students(request: Request, file: UploadFile = File(...), session=Depends(get_session)):
    """Replace all students with this CSV (all-or-nothing). Deletes existing allocation runs."""
    return run_import(request, file, session, import_students)


@router.get("", response_model=list[StudentOut])
def list_students(session=Depends(get_session)):
    students = session.scalars(select(Student).order_by(Student.external_id)).all()
    return [StudentOut(student_id=s.external_id, name=s.name, city=s.city, address=s.address,
                       lat=s.lat, lng=s.lng) for s in students]
