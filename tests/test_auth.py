import secrets
from datetime import datetime, timedelta, timezone

import jwt
import pytest

# Generated at import time so no password literal lives in the repository.
VALID_PASSWORD = secrets.token_urlsafe(24)


def _register(client, username, password):
    return client.post(
        "/auth/register", json={"username": username, "password": password}
    )


def test_register_and_login(client):
    password = secrets.token_urlsafe(24)
    assert _register(client, "carol", password).status_code == 201

    response = client.post(
        "/auth/login", json={"username": "carol", "password": password}
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["token_type"] == "Bearer"
    assert body["access_token"].count(".") == 2


def test_password_is_stored_hashed(app, client):
    password = secrets.token_urlsafe(24)
    _register(client, "carol", password)

    from app.db import get_db

    with app.app_context():
        stored = get_db().execute("SELECT password_hash FROM users").fetchone()[0]
    assert password not in stored
    assert stored.startswith("scrypt:")


def test_duplicate_username_is_rejected(client):
    password = secrets.token_urlsafe(24)
    assert _register(client, "carol", password).status_code == 201
    assert _register(client, "carol", password).status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"username": "carol"},
        {"username": "ab", "password": VALID_PASSWORD},
        {"username": "carol; DROP TABLE users", "password": VALID_PASSWORD},
        {"username": "carol", "password": "short"},
        {"username": "carol", "password": "x" * 500},
        {"username": ["carol"], "password": VALID_PASSWORD},
    ],
)
def test_register_validates_input(client, payload):
    assert client.post("/auth/register", json=payload).status_code == 400


def test_register_rejects_non_json_body(client):
    response = client.post("/auth/register", data="not json")
    assert response.status_code == 400


def test_oversized_body_is_rejected(client):
    response = client.post(
        "/auth/register", json={"username": "carol", "password": "x" * 100_000}
    )
    assert response.status_code == 413


def test_login_wrong_password_and_unknown_user_look_the_same(client):
    _register(client, "carol", secrets.token_urlsafe(24))

    wrong = client.post(
        "/auth/login", json={"username": "carol", "password": secrets.token_urlsafe(24)}
    )
    unknown = client.post(
        "/auth/login", json={"username": "nobody", "password": secrets.token_urlsafe(24)}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.get_json() == unknown.get_json()


def test_sql_injection_in_login_does_not_bypass_auth(client):
    _register(client, "carol", secrets.token_urlsafe(24))
    response = client.post(
        "/auth/login", json={"username": "carol' OR '1'='1' --", "password": "x"}
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/notes"),
        ("post", "/notes"),
        ("get", "/notes/1"),
        ("put", "/notes/1"),
        ("delete", "/notes/1"),
    ],
)
def test_notes_endpoints_require_a_token(client, method, path):
    response = getattr(client, method)(path)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "header",
    ["", "Bearer", "Bearer not-a-jwt", "Basic abc", "Token abc"],
)
def test_malformed_authorization_header_is_rejected(client, header):
    response = client.get("/notes", headers={"Authorization": header})
    assert response.status_code == 401


def _forge(app, key=None, algorithm="HS256", **overrides):
    now = datetime.now(timezone.utc)
    claims = {"sub": "1", "iat": now, "exp": now + timedelta(minutes=5)}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key or app.config["SECRET_KEY"], algorithm=algorithm)


def test_token_signed_with_another_key_is_rejected(app, client, alice):
    token = _forge(app, key=secrets.token_urlsafe(48))
    response = client.get("/notes", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_expired_token_is_rejected(app, client, alice):
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    token = _forge(app, iat=past, exp=past + timedelta(minutes=5))
    response = client.get("/notes", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_token_without_expiry_is_rejected(app, client, alice):
    token = _forge(app, exp=None)
    response = client.get("/notes", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_unsigned_alg_none_token_is_rejected(app, client, alice):
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": "1", "iat": now, "exp": now + timedelta(minutes=5)},
        key=None,
        algorithm="none",
    )
    response = client.get("/notes", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_valid_token_for_unknown_user_is_rejected(app, client):
    token = _forge(app, sub="9999")
    response = client.get("/notes", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_correctly_signed_token_is_accepted(app, client, alice):
    """Control case: proves the rejections above are not false positives."""
    token = _forge(app)
    response = client.get("/notes", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
