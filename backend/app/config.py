"""Settings from environment variables (and a local .env file in development).

Real environment variables always win over .env, so hosting settings (Render)
are never overridden by a stray file.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER_PASSWORDS = {"change-me"}
PLACEHOLDER_SECRETS = {"change-me-to-a-long-random-string"}
MIN_SECRET_LENGTH = 32


class ConfigError(RuntimeError):
    """Settings are missing or unsafe; the app refuses to start."""


@dataclass(frozen=True)
class Settings:
    admin_username: str
    admin_password: str
    jwt_secret: str
    database_url: str | None = None  # None -> db.DEFAULT_DATABASE_URL
    jwt_expire_hours: int = 8
    max_upload_bytes: int = 2_000_000  # far above any demo file
    static_dir: str | None = None  # built frontend; None -> <repo>/frontend/dist
    trusted_proxy_hops: int = 0  # proxies in front of the app that append to X-Forwarded-For


def _positive_int(name, default):
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}") from None
    if value <= 0:
        raise ConfigError(f"{name} must be above 0, got {value}")
    return value


def _non_negative_int(name, default):
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    if not (raw.isascii() and raw.isdigit()) or int(raw) > 10:
        raise ConfigError(f"{name} must be a whole number from 0 to 10, got {raw!r}")
    return int(raw)


def get_settings(env_file=None):
    """Load .env (without overriding real env vars), read and validate settings."""
    load_dotenv(env_file or REPO_ROOT / ".env", override=False)

    username = os.getenv("ADMIN_USERNAME", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    secret = os.getenv("JWT_SECRET", "")
    if not username:
        raise ConfigError("ADMIN_USERNAME is not set")
    if not password or password in PLACEHOLDER_PASSWORDS:
        raise ConfigError("ADMIN_PASSWORD is not set (or still the .env.example placeholder)")
    if secret in PLACEHOLDER_SECRETS or len(secret) < MIN_SECRET_LENGTH:
        raise ConfigError(f"JWT_SECRET must be a random string of at least {MIN_SECRET_LENGTH} characters")

    return Settings(
        admin_username=username,
        admin_password=password,
        jwt_secret=secret,
        database_url=os.getenv("DATABASE_URL") or None,
        jwt_expire_hours=_positive_int("JWT_EXPIRE_HOURS", 8),
        max_upload_bytes=_positive_int("MAX_UPLOAD_BYTES", 2_000_000),
        static_dir=os.getenv("STATIC_DIR") or None,
        trusted_proxy_hops=_non_negative_int("TRUSTED_PROXY_HOPS", 0),
    )
