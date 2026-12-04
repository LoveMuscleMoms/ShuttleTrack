"""ShuttleTrack – Campus Shuttle Management System (Release 1.0).

Application factory: `create_app()` builds the Flask application, the
dependency container and registers the web blueprints.
"""
import logging
from datetime import timedelta

from flask import Flask, g, jsonify, render_template, request

from .config import Config
from .container import Container
from .errors import AppError
from .timeutil import fmt12, fmt_date, fmt_instant, WEEKDAYS, WEEKDAYS_SHORT

__version__ = "1.0.0"


def create_app(config_class=Config, clock=None, db=None, overrides=None):
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(config_class)
    if overrides:
        app.config.update(overrides)
    app.permanent_session_lifetime = timedelta(minutes=app.config["SESSION_MINUTES"])
    if app.config["ENV"] == "production" and app.config["SECRET_KEY"] == "dev-only-secret-change-me":
        raise RuntimeError("SECRET_KEY must be set in production.")

    container = Container(app.config, clock=clock, db=db)
    app.extensions["container"] = container

    from .web import security
    from .web.admin_views import bp as admin_bp
    from .web.api import bp as api_bp
    from .web.auth_views import bp as auth_bp
    from .web.student_views import bp as student_bp

    security.init_app(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(api_bp, url_prefix="/api")

    app.jinja_env.globals.update(fmt12=fmt12, fmt_date=fmt_date, fmt_instant=fmt_instant,
                                 WEEKDAYS=WEEKDAYS, WEEKDAYS_SHORT=WEEKDAYS_SHORT, app_version=__version__)

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"
        if app.config["ENV"] == "production":
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.path.startswith("/api/") or getattr(g, "user", None):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(AppError)
    def handle_app_error(err):
        if request.path.startswith("/api/"):
            return jsonify(err.to_dict()), err.status
        return render_template("error.html", status=err.status, message=err.message), err.status

    @app.errorhandler(404)
    def not_found(_):
        if request.path.startswith("/api/"):
            return jsonify({"error": {"code": "NOT_FOUND", "message": "Endpoint not found."}}), 404
        return render_template("error.html", status=404, message="That page does not exist."), 404

    @app.errorhandler(500)
    def server_error(err):
        logging.getLogger(__name__).exception("Unhandled error: %s", err)
        if request.path.startswith("/api/"):
            return jsonify({"error": {"code": "INTERNAL_ERROR", "message": "Something went wrong. Please try again."}}), 500
        return render_template("error.html", status=500, message="Something went wrong. Please try again."), 500

    @app.teardown_appcontext
    def _noop(_exc):
        pass

    @app.cli.command("purge-audit")
    def purge_audit():
        """Deletes audit entries older than 90 days (NFR-SE-7)."""
        c = app.extensions["container"]
        n = c.audit_repo.purge_older_than(c.clock.now() - timedelta(days=app.config["AUDIT_RETENTION_DAYS"]))
        print(f"Removed {n} audit entries.")

    return app
