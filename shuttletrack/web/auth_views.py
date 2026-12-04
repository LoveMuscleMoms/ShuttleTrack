"""Controller for UC-01 Register Account and UC-02 Log In."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from ..errors import AccountLockedError, AuthenticationError, ConflictError, ValidationError
from .security import container, end_session, start_session

bp = Blueprint("auth", __name__)


def _home_for(user):
    return url_for("admin.dashboard") if user.is_admin() else url_for("student.routes")


def _safe_next(target):
    return target if target and target.startswith("/") and not target.startswith("//") else None


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user and request.method == "GET":
        return redirect(_home_for(g.user))
    errors, message, email = {}, None, request.args.get("email", "")
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        try:
            user = container().auth.login(email, request.form.get("password", ""))
            start_session(user)
            nxt = _safe_next(request.form.get("next"))
            if nxt and (user.is_admin() or not nxt.startswith("/admin")):
                return redirect(nxt)
            return redirect(_home_for(user))
        except ValidationError as e:
            errors = e.fields
        except (AuthenticationError, AccountLockedError) as e:
            message = e.message
    status = 200 if request.method == "GET" or not (errors or message) else 400
    return render_template("auth/login.html", errors=errors, message=message, email=email,
                           next=request.values.get("next", "")), status


@bp.route("/register", methods=["GET", "POST"])
def register():
    errors, message, values = {}, None, {}
    if request.method == "POST":
        values = {k: request.form.get(k, "") for k in ("full_name", "email", "password", "confirm_password")}
        try:
            user = container().auth.register(values)
            flash("Account created – please log in.", "success")
            return redirect(url_for("auth.login", email=user.email))
        except (ValidationError, ConflictError) as e:
            errors, message = e.fields, e.message
            values["password"] = values["confirm_password"] = ""     # 4a: keep values except passwords
    status = 400 if errors else 200
    return render_template("auth/register.html", errors=errors, message=message, values=values), status


@bp.route("/logout", methods=["POST"])
def logout():
    end_session()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
