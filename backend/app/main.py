"""FastAPI application factory.

Run with:  uvicorn app.main:create_app --factory   (from the backend/ folder)
--factory means importing this module never needs settings, so tests can import it freely.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.auth import RateLimiter
from app.config import REPO_ROOT, get_settings
from app.db import init_db, make_engine, make_session_factory
from app.routers import auth, centers, dataset, lookup, runs, students
from app.services import geocoding

LOGIN_MAX_FAILURES, LOGIN_WINDOW_S = 5, 15 * 60
LOOKUP_MAX, LOOKUP_WINDOW_S = 30, 60


def create_app(settings=None, engine=None, geocoder_factory=None):
    settings = settings or get_settings()
    engine = engine or make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app):
        init_db(engine)
        yield

    app = FastAPI(title="SeatWise API", version="0.1",
                  description="Distance-aware exam center allocation", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.geocoder_factory = geocoder_factory or geocoding.make_geocoder
    app.state.login_limiter = RateLimiter(LOGIN_MAX_FAILURES, LOGIN_WINDOW_S)
    app.state.lookup_limiter = RateLimiter(LOOKUP_MAX, LOOKUP_WINDOW_S)

    for module in (auth, centers, students, dataset, runs, lookup):
        app.include_router(module.router, prefix="/api")

    @app.get("/api/health", tags=["health"])
    def health():
        """Cheap liveness check for the host. Never touches the database (lets Neon sleep)."""
        return {"status": "ok"}

    @app.get("/api/health/db", tags=["health"])
    def health_db():
        """Full check: can we reach the database?"""
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "error", "database": "unavailable"},
                                status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
        return {"status": "ok", "database": "ok"}

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def api_not_found(path: str):
        # Unknown API paths get a JSON 404 instead of falling through to the frontend.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")

    _mount_frontend(app, Path(settings.static_dir) if settings.static_dir else REPO_ROOT / "frontend" / "dist")
    return app


def _mount_frontend(app, static_dir):
    """Serve the built React app, with index.html for client-side routes like /admin/login."""
    index = static_dir / "index.html"
    if not index.is_file():
        return  # no build yet (development, tests without a frontend)
    root = static_dir.resolve()
    if (static_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        candidate = (root / path).resolve()
        # Only serve real files inside the build folder; anything else (including
        # "../" tricks) gets index.html and the React router decides.
        if path and candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)
