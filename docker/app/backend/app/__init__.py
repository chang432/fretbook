"""Flask application factory for the Fretbook backend."""

from flask import Flask, jsonify

from .api import api
from .purchases import purchases
from .sheets import MAX_UPLOAD_BYTES, sheets


def create_app() -> Flask:
    app = Flask(__name__)
    # The sheet upload is the largest body any route takes (Stripe's webhook
    # events are far smaller), so the app's own ceiling is that route's. Set here rather than checked in the route because this is
    # what makes werkzeug refuse an oversized body before reading it into
    # memory — a check inside the handler would already be too late.
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

    @app.errorhandler(413)
    def too_large(_error):
        """JSON, like every other answer under /api. Werkzeug raises this
        before the route is reached, so its own HTML page is what a caller
        would otherwise get from an API that speaks nothing but JSON."""
        return jsonify(error="that sheet is too large to save"), 413

    # Caddy already owns the /api prefix on the public side, but the blueprints
    # carry it too so the app behaves identically when run directly.
    app.register_blueprint(api, url_prefix="/api")
    # Saved sheets, read from and written to the private R2 bucket.
    app.register_blueprint(sheets, url_prefix="/api")
    app.register_blueprint(purchases, url_prefix="/api")
    return app
