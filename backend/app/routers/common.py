"""Upload handling shared by the centers and students routers."""

from fastapi import HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse

from app.schemas import ImportReportOut


def _too_large(limit):
    return HTTPException(413,
                         f"file too large (limit {limit / 1_000_000:g} MB)")


def read_limited(request: Request, file: UploadFile, limit):
    """Read the uploaded file, refusing anything over `limit` bytes with a 413."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit + 64_000:  # small allowance for form overhead
        raise _too_large(limit)
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise _too_large(limit)
    return data


def run_import(request: Request, file: UploadFile, session, importer):
    """Validate + import one CSV upload. 200 with the report, or 400 with the report if rejected."""
    state = request.app.state
    data = read_limited(request, file, state.settings.max_upload_bytes)
    # A fresh geocoder per upload: its cap, time limit and stats belong to this request only.
    geocoder = state.geocoder_factory(state.session_factory)
    try:
        report = importer(session, data, geocoder)
    finally:
        geocoder.close()
    body = ImportReportOut(
        ok=report.ok, total_rows=report.total_rows, imported=report.imported,
        errors=[{"row": e.row, "column": e.column, "message": e.message} for e in report.errors],
        geocoded=report.geocoded, cache_hits=report.cache_hits,
    )
    return JSONResponse(body.model_dump(), status_code=status.HTTP_200_OK if report.ok else status.HTTP_400_BAD_REQUEST)
