"""Registration, login and the decorator that protects the notes endpoints."""

import functools
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

import jwt
from flask import Blueprint, current_app, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from . import validation
from .db import get_db

bp = Blueprint("auth", __name__, url_prefix="/auth")

JWT_ALGORITHM = "HS256"

# Hash of a random value, computed once at import time. Login checks the
# submitted password against it when the username does not exist, so that
# "unknown user" and "wrong password" take a similar amount of time.
_DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(32))


def issue_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(seconds=current_app.config["TOKEN_TTL_SECONDS"]),
    }
    return jwt.encode(claims, current_app.config["SECRET_KEY"], algorithm=JWT_ALGORITHM)


def _unauthorized():
    response = jsonify(error="Unauthorized")
    response.status_code = 401
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


def login_required(view):
    """Reject the request unless it carries a valid, unexpired Bearer token.

    On success the authenticated user's id is stored in ``g.user_id``. It is
    the only source of identity used by the notes endpoints: the client can
    never choose whose notes it is acting on.
    """

    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            return _unauthorized()
        try:
            claims = jwt.decode(
                token,
                current_app.config["SECRET_KEY"],
                # Pinning the algorithm list blocks "alg: none" and
                # algorithm-confusion tokens.
                algorithms=[JWT_ALGORITHM],
                options={"require": ["exp", "iat", "sub"]},
            )
            user_id = int(claims["sub"])
        except (jwt.InvalidTokenError, ValueError):
            return _unauthorized()

        # The account may have been deleted after the token was issued.
        row = get_db().execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return _unauthorized()

        g.user_id = user_id
        return view(*args, **kwargs)

    return wrapped


@bp.post("/register")
def register():
    data = validation.json_object(request)
    name = validation.username(data.get("username"))
    secret = validation.password(data.get("password"))

    db = get_db()
    try:
        cursor = db.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (name, generate_password_hash(secret)),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return jsonify(error="username already taken"), 409
    return jsonify(id=cursor.lastrowid, username=name), 201


@bp.post("/login")
def login():
    data = validation.json_object(request)
    name = data.get("username")
    secret = data.get("password")
    if not isinstance(name, str) or not isinstance(secret, str):
        raise validation.ValidationError("username and password are required")

    row = get_db().execute(
        "SELECT id, password_hash FROM users WHERE username = ?", (name,)
    ).fetchone()
    stored_hash = row["password_hash"] if row else _DUMMY_HASH
    password_ok = check_password_hash(stored_hash, secret)
    if row is None or not password_ok:
        # Same answer for "no such user" and "wrong password".
        return jsonify(error="invalid username or password"), 401

    return jsonify(
        access_token=issue_token(row["id"]),
        # "Bearer" is the OAuth 2.0 token type label, not a credential.
        # bandit B106 flags it because the argument name contains "token".
        token_type="Bearer",  # nosec B106
        expires_in=current_app.config["TOKEN_TTL_SECONDS"],
    )
