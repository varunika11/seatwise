"""Shared FastAPI dependencies."""

from fastapi import Request


def get_session(request: Request):
    """One database session per request, always closed afterwards."""
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_settings(request: Request):
    return request.app.state.settings
