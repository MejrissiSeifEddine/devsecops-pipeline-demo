import secrets

import pytest

from app import create_app
from app.config import ConfigError


def test_app_refuses_to_start_without_secret(monkeypatch, tmp_path):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ConfigError):
        create_app({"DATABASE_PATH": str(tmp_path / "x.db")})


def test_app_refuses_short_secret(tmp_path):
    with pytest.raises(ConfigError):
        create_app({"SECRET_KEY": "x" * 8, "DATABASE_PATH": str(tmp_path / "x.db")})


def test_app_refuses_bad_token_ttl(tmp_path):
    with pytest.raises(ConfigError):
        create_app(
            {
                "SECRET_KEY": secrets.token_urlsafe(48),
                "DATABASE_PATH": str(tmp_path / "x.db"),
                "TOKEN_TTL_SECONDS": "forever",
            }
        )


def test_debug_is_off(app):
    assert app.debug is False
