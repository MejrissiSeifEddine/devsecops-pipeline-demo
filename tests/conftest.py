"""Shared fixtures.

No credential is written in this file: the signing key and every password
are generated at runtime, so secret scanners have nothing to flag and the
tests cannot accidentally depend on a "well-known" value.
"""

import secrets

import pytest

from app import create_app


@pytest.fixture()
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": secrets.token_urlsafe(48),
            "DATABASE_PATH": str(tmp_path / "test.db"),
        }
    )


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def make_user(client):
    """Register a user, log in, and return (auth headers, password)."""

    def _make_user(username: str):
        password = secrets.token_urlsafe(24)
        response = client.post(
            "/auth/register", json={"username": username, "password": password}
        )
        assert response.status_code == 201
        response = client.post(
            "/auth/login", json={"username": username, "password": password}
        )
        assert response.status_code == 200
        token = response.get_json()["access_token"]
        return {"Authorization": f"Bearer {token}"}, password

    return _make_user


@pytest.fixture()
def alice(make_user):
    headers, _ = make_user("alice")
    return headers


@pytest.fixture()
def bob(make_user):
    headers, _ = make_user("bob")
    return headers
