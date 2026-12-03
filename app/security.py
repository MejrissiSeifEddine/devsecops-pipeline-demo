"""Response headers and JSON error handling."""

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from .validation import ValidationError

SECURITY_HEADERS = {
    # The API only returns JSON, so nothing may be loaded or framed.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    # Responses contain tokens and private notes: never cache them.
    "Cache-Control": "no-store",
    # Only honoured by browsers over HTTPS; TLS is terminated in front of the app.
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


def init_app(app: Flask) -> None:
    @app.after_request
    def set_security_headers(response):
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.errorhandler(ValidationError)
    def handle_validation_error(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        return jsonify(error=error.name), error.code

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        # Log the details server-side, return nothing useful to an attacker.
        app.logger.exception("unhandled error: %s", error)
        return jsonify(error="Internal Server Error"), 500
