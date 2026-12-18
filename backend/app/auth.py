"""Admin login (single account from settings), JWT tokens, rate limiting and name matching."""

import hmac
import time
import unicodedata
from collections import deque
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

ALGORITHM = "HS256"
SUBJECT = "admin"

_bearer = HTTPBearer(auto_error=False)


def check_credentials(settings, username, password):
    """Constant-time comparison of both fields, so timing doesn't reveal near misses."""
    user_ok = hmac.compare_digest(username.encode(), settings.admin_username.encode())
    pass_ok = hmac.compare_digest(password.encode(), settings.admin_password.encode())
    return user_ok and pass_ok


def create_token(settings, now=None):
    now = now or datetime.now(timezone.utc)
    expires = now + timedelta(hours=settings.jwt_expire_hours)
    payload = {"sub": SUBJECT, "iat": now, "exp": expires}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM), int((expires - now).total_seconds())


def _unauthorized(detail):
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def require_admin(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)):
    """FastAPI dependency: 401 unless the request carries a valid, unexpired admin token."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("not authenticated")
    try:
        payload = jwt.decode(credentials.credentials, request.app.state.settings.jwt_secret,
                             algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError:
        raise _unauthorized("token expired") from None
    except jwt.InvalidTokenError:
        raise _unauthorized("invalid token") from None
    if payload.get("sub") != SUBJECT:
        raise _unauthorized("invalid token")
    return payload


class RateLimiter:
    """Allow at most `max_events` per key within a sliding `window_s`.

    In memory and per process (fine for a single-instance MVP). Old timestamps
    are dropped on every call and idle keys are swept periodically, so memory
    stays bounded even if someone scans the endpoint from many addresses.
    """

    SWEEP_EVERY = 1000

    def __init__(self, max_events, window_s, clock=time.monotonic):
        self.max_events = max_events
        self.window_s = window_s
        self.clock = clock
        self._events = {}  # key -> deque of timestamps
        self._calls = 0

    def _prune(self, key, now):
        events = self._events.get(key)
        if events is None:
            return None
        while events and now - events[0] >= self.window_s:
            events.popleft()
        if not events:
            del self._events[key]
            return None
        return events

    def _maybe_sweep(self, now):
        self._calls += 1
        if self._calls % self.SWEEP_EVERY == 0:
            for key in list(self._events):
                self._prune(key, now)

    def is_limited(self, key):
        """True if `key` has used up its allowance (doesn't record anything)."""
        now = self.clock()
        self._maybe_sweep(now)
        events = self._prune(key, now)
        return events is not None and len(events) >= self.max_events

    def record(self, key):
        now = self.clock()
        self._prune(key, now)
        self._events.setdefault(key, deque()).append(now)

    def __len__(self):
        return len(self._events)


def client_key(request):
    """The client IP used for rate limiting.

    Behind N trusted proxies, each one appends the address it saw to X-Forwarded-For,
    so the real client is the Nth entry from the right. Entries further left were
    written by the client and can be faked, so they are never used. (Don't rely on
    uvicorn's --forwarded-allow-ips='*': it takes the leftmost, client-controlled entry.)
    """
    peer = request.client.host if request.client else "unknown"
    hops = request.app.state.settings.trusted_proxy_hops
    if hops <= 0:
        return peer
    entries = [e.strip() for e in request.headers.get("x-forwarded-for", "").split(",") if e.strip()]
    if len(entries) < hops:
        return peer  # didn't come through all the proxies
    return entries[-hops]


def normalize_name(name):
    """NFC Unicode form, single spaces, caseless: 'Asha  RAO' == 'asha rao', NFD 'René' == NFC 'René'."""
    return " ".join(unicodedata.normalize("NFC", name).split()).casefold()
