"""Session handling, role-based access control and CSRF protection.

* The session is a signed, HttpOnly, SameSite=Strict cookie (NFR-SE-5).
* It ends after 30 minutes without activity; every request slides the
  window forward (FR-1.5).
* Role checks run on the server for every request (NFR-SE-3, FR-1.7).
* Every POST must carry the session's CSRF token.
"""
from functools import wraps

from flask import abort, current_app, flash, g, jsonify, redirect, request, session, url_for

from ..errors import ForbiddenError
from ..models import User
from ..security import new_csrf_token, tokens_match

PUBLIC_ENDPOINTS = {"auth.login", "auth.register", "auth.logout", "static", "api.health"}


def container():
    return current_app.extensions["container"]


def init_app(app):
    @app.before_request
    def load_session():
        c = container()
        now = c.clock.now().timestamp()
        g.user = None
        g.session_expired = False
        user_id = session.get("user_id")
        if user_id:
            last_seen = session.get("last_seen", 0)
            if now - last_seen > current_app.config["SESSION_MINUTES"] * 60:
                session.clear()
                g.session_expired = True
            else:
                g.user = c.auth.get_user(user_id)
                if g.user is None:
                    session.clear()
                else:
                    session["last_seen"] = now
                    session.permanent = True
        if "csrf" not in session:
            session["csrf"] = new_csrf_token()
        if request.method == "POST" and request.endpoint != "static":
            sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
            if not tokens_match(sent, session.get("csrf")):
                if request.path.startswith("/api/"):
                    return jsonify({"error": {"code": "CSRF", "message": "Invalid or missing CSRF token."}}), 400
                abort(400, description="Your form expired. Please go back, reload the page and try again.")

    @app.context_processor
    def inject():
        return {"current_user": g.get("user")}

    # A global (not a context variable) so imported macros can use it too.
    app.jinja_env.globals["csrf_token"] = lambda: session.get("csrf", "")


def start_session(user):
    """Log-in: a fresh session prevents session fixation."""
    session.clear()
    session["user_id"] = user.id
    session["role"] = user.role
    session["last_seen"] = container().clock.now().timestamp()
    session["csrf"] = new_csrf_token()
    session.permanent = True


def end_session():
    session.clear()


def _unauthenticated():
    if request.path.startswith("/api/"):
        return jsonify({"error": {"code": "UNAUTHENTICATED", "message": "Please log in."}}), 401
    if g.get("session_expired"):
        flash("Your session ended after 30 minutes of inactivity. Please log in again.", "info")
    return redirect(url_for("auth.login", next=request.full_path.rstrip("?") if request.method == "GET" else None))


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.get("user") is None:
            return _unauthenticated()
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.get("user") is None:
            return _unauthenticated()
        if g.user.role != User.ROLE_ADMIN:
            raise ForbiddenError()
        return view(*args, **kwargs)
    return wrapper
