"""Notes API: application factory."""

from flask import Flask

from . import auth, db, notes, security
from .config import load_config


def create_app(config_overrides: dict | None = None) -> Flask:
    """Build and configure the Flask application.

    ``config_overrides`` is used by the tests to inject a throw-away secret
    and a temporary database path instead of reading the environment.
    """
    app = Flask(__name__)
    app.config.update(load_config(config_overrides))

    db.init_app(app)
    security.init_app(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(notes.bp)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    return app
