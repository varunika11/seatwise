from fastapi import APIRouter, HTTPException, Request, status

from app.auth import check_credentials, client_key, create_token
from app.schemas import LoginIn, TokenOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request):
    state = request.app.state
    key = client_key(request)
    if state.login_limiter.is_limited(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed logins; try again later")
    if not check_credentials(state.settings, body.username, body.password):
        state.login_limiter.record(key)  # only failures count
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid username or password")
    token, expires_in = create_token(state.settings)
    return TokenOut(access_token=token, expires_in=expires_in)
