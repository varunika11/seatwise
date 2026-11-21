from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy import select

from app.auth import require_admin
from app.deps import get_session
from app.models import Center
from app.routers.common import run_import
from app.schemas import CenterOut, ImportReportOut
from app.services.csv_import import import_centers

router = APIRouter(prefix="/centers", tags=["centers"], dependencies=[Depends(require_admin)])


# Plain def (not async): geocoding sleeps and makes blocking HTTP calls, so FastAPI
# runs this in a worker thread instead of freezing the event loop.
@router.post("/upload", response_model=ImportReportOut,
             responses={400: {"model": ImportReportOut, "description": "file rejected; nothing imported"},
                        413: {"description": "file too large"}})
def upload_centers(request: Request, file: UploadFile = File(...), session=Depends(get_session)):
    """Replace all centers with this CSV (all-or-nothing). Deletes existing allocation runs."""
    return run_import(request, file, session, import_centers)


@router.get("", response_model=list[CenterOut])
def list_centers(session=Depends(get_session)):
    centers = session.scalars(select(Center).order_by(Center.center_code)).all()
    return [CenterOut(center_code=c.center_code, name=c.name, city=c.city, address=c.address,
                      capacity=c.capacity, lat=c.lat, lng=c.lng) for c in centers]
