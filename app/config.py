"""Configuration is read from environment variables only.

There is deliberately no default for SECRET_KEY: the application refuses to
start without one, so a forgotten setting cannot silently become a known,
guessable signing key.
"""

import os

MIN_SECRET_LENGTH = 32


class ConfigError(RuntimeError):
    """Raised at start-up when the configuration is missing or unsafe."""


def load_config(overrides: dict | None = None) -> dict:
    config = {
        "SECRET_KEY": os.environ.get("SECRET_KEY", ""),
        "DATABASE_PATH": os.environ.get("DATABASE_PATH", "notes.db"),
        "TOKEN_TTL_SECONDS": os.environ.get("TOKEN_TTL_SECONDS", "900"),
        # Reject request bodies larger than 64 KiB before parsing them.
        "MAX_CONTENT_LENGTH": 64 * 1024,
        "DEBUG": False,
        "TESTING": False,
    }
    if overrides:
        config.update(overrides)

    if len(config["SECRET_KEY"]) < MIN_SECRET_LENGTH:
        raise ConfigError(
            f"SECRET_KEY must be set and at least {MIN_SECRET_LENGTH} characters long"
        )

    try:
        config["TOKEN_TTL_SECONDS"] = int(config["TOKEN_TTL_SECONDS"])
    except (TypeError, ValueError) as exc:
        raise ConfigError("TOKEN_TTL_SECONDS must be an integer") from exc
    if not 60 <= config["TOKEN_TTL_SECONDS"] <= 86400:
        raise ConfigError("TOKEN_TTL_SECONDS must be between 60 and 86400")

    return config
