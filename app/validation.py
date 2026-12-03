"""Input validation helpers.

Each helper returns the cleaned value or raises ``ValidationError`` with a
message that is safe to show to the client.
"""

import re

from flask import Request

USERNAME_RE = re.compile(r"[A-Za-z0-9_]{3,32}")
PASSWORD_MIN = 12
PASSWORD_MAX = 128
TITLE_MAX = 200
BODY_MAX = 10_000


class ValidationError(ValueError):
    """The request body is missing a field or a field has a bad value."""


def json_object(request: Request) -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("request body must be a JSON object")
    return data


def username(value: object) -> str:
    if not isinstance(value, str) or not USERNAME_RE.fullmatch(value):
        raise ValidationError(
            "username must be 3-32 characters: letters, digits or underscore"
        )
    return value


def password(value: object) -> str:
    if not isinstance(value, str) or not PASSWORD_MIN <= len(value) <= PASSWORD_MAX:
        raise ValidationError(
            f"password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters long"
        )
    return value


def title(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > TITLE_MAX:
        raise ValidationError(f"title must be 1-{TITLE_MAX} characters long")
    return value.strip()


def body(value: object) -> str:
    if not isinstance(value, str) or len(value) > BODY_MAX:
        raise ValidationError(f"body must be a string of at most {BODY_MAX} characters")
    return value
