import os
import unicodedata

import pytest

from app.auth import normalize_name
from app.config import ConfigError, get_settings

KEYS = ["ADMIN_USERNAME", "ADMIN_PASSWORD", "JWT_SECRET", "DATABASE_URL", "JWT_EXPIRE_HOURS",
        "MAX_UPLOAD_BYTES", "STATIC_DIR", "TRUSTED_PROXY_HOPS"]
GOOD = {"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "a-real-password", "JWT_SECRET": "k" * 40}


@pytest.fixture
def env(monkeypatch, tmp_path):
    """An isolated os.environ (python-dotenv writes into it) and an empty .env file."""
    monkeypatch.setattr(os, "environ", {k: v for k, v in os.environ.items() if k not in KEYS})
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    return env_file


def settings_with(env_file, **values):
    os.environ.update(values)
    return get_settings(env_file=env_file)


def test_valid_settings(env):
    s = settings_with(env, **GOOD, JWT_EXPIRE_HOURS="2")
    assert (s.admin_username, s.jwt_expire_hours, s.max_upload_bytes) == ("admin", 2, 2_000_000)


@pytest.mark.parametrize("override, message", [
    ({"JWT_SECRET": ""}, "JWT_SECRET"),
    ({"JWT_SECRET": "change-me-to-a-long-random-string"}, "JWT_SECRET"),
    ({"JWT_SECRET": "short"}, "JWT_SECRET"),
    ({"ADMIN_PASSWORD": "change-me"}, "ADMIN_PASSWORD"),
    ({"ADMIN_PASSWORD": ""}, "ADMIN_PASSWORD"),
    ({"ADMIN_USERNAME": ""}, "ADMIN_USERNAME"),
    ({"JWT_EXPIRE_HOURS": "0"}, "JWT_EXPIRE_HOURS"),
    ({"MAX_UPLOAD_BYTES": "lots"}, "MAX_UPLOAD_BYTES"),
])
def test_unsafe_settings_refused(env, override, message):
    with pytest.raises(ConfigError, match=message):
        settings_with(env, **{**GOOD, **override})


def test_dotenv_read_but_never_overrides_real_env(env):
    env.write_text("ADMIN_USERNAME=from-file\nADMIN_PASSWORD=file-password\nJWT_SECRET=" + "f" * 40 + "\n",
                   encoding="utf-8")
    os.environ["ADMIN_USERNAME"] = "from-real-env"
    s = get_settings(env_file=env)
    assert s.admin_username == "from-real-env"  # real environment wins
    assert s.admin_password == "file-password"  # missing values come from .env


def test_normalize_name():
    nfd = unicodedata.normalize("NFD", "René")
    assert nfd != "René" and normalize_name(nfd) == normalize_name("René")
    assert normalize_name("  Asha   RAO ") == normalize_name("asha rao") == "asha rao"


def test_trusted_proxy_hops(env):
    assert settings_with(env, **GOOD).trusted_proxy_hops == 0
    assert settings_with(env, **GOOD, TRUSTED_PROXY_HOPS="1").trusted_proxy_hops == 1


@pytest.mark.parametrize("value", ["-1", "one", "11"])
def test_trusted_proxy_hops_invalid(env, value):
    with pytest.raises(ConfigError, match="TRUSTED_PROXY_HOPS"):
        settings_with(env, **GOOD, TRUSTED_PROXY_HOPS=value)
