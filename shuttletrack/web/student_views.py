"""Controller for the student pages (UC-03 – UC-08)."""
from flask import Blueprint, g, render_template, request

from ..errors import ValidationError
from .security import container, login_required

bp = Blueprint("student", __name__)


def partial(template, full_template, **ctx):
    """Pages that auto-refresh (CI-3) re-request themselves with ?partial=1."""
    return render_template(template if request.args.get("partial") else full_template, **ctx)


@bp.route("/")
@login_required
def routes():
    """UC-03 View Routes."""
    return render_template("student/routes.html", routes=container().routes.list_for_students(g.user), active="routes")


@bp.route("/routes/<int:route_id>")
@login_required
def route_details(route_id):
    """UC-04 View Route Stops (extends UC-03)."""
    c = container()
    return render_template("student/route_details.html", r=c.routes.details(route_id, g.user),
                           serving=None, active="routes")


@bp.route("/schedules")
@login_required
def schedules():
    """UC-05 View Schedules."""
    c = container()
    all_routes = c.route_repo.find_all()
    route_id = request.args.get("route", type=int) or (all_routes[0].id if all_routes else None)
    data = c.schedules.timetable_for(route_id, request.args.get("day"), g.user) if route_id else None
    return render_template("student/schedules.html", routes=all_routes, data=data, route_id=route_id, active="schedules")


@bp.route("/stops")
@login_required
def stops():
    c = container()
    return render_template("student/stops.html", stops=c.stops.list(), active="routes")


@bp.route("/stops/<int:stop_id>")
@login_required
def stop_arrivals(stop_id):
    """UC-06 View Estimated Arrival Times (refreshes every 60 s, FR-4.5)."""
    c = container()
    return partial("student/_arrivals.html", "student/stop_arrivals.html", a=c.arrivals.arrivals_at_stop(stop_id), active="routes")


@bp.route("/finder", methods=["GET", "POST"])
@login_required
def finder():
    """UC-07 Find Route."""
    c = container()
    result, errors, message = None, {}, None
    origin = request.values.get("origin", "")
    destination = request.values.get("destination", "")
    if request.method == "POST":
        try:
            result = c.planner.search(origin, destination, g.user)
        except ValidationError as e:
            errors, message = e.fields, e.message
    return render_template("student/finder.html", options=c.planner.options(), result=result, errors=errors,
                           message=message, origin=origin, destination=destination, active="finder"), (400 if errors else 200)


@bp.route("/alerts")
@login_required
def alerts():
    """UC-08 View Service Alerts."""
    return render_template("student/alerts.html", alerts=container().alerts.list_active(), active="alerts")


@bp.route("/partials/banner")
@login_required
def banner():
    """Alert banner fragment polled by every student page (FR-6.1, CI-3)."""
    return render_template("student/_banner.html", banner_alerts=container().alerts.list_active())


@bp.route("/help")
def help_page():
    """In-app Help / FAQ and privacy notice (SRS §2.6, §6.3)."""
    return render_template("student/help.html", active="help")


@bp.app_context_processor
def banner_context():
    # The alert banner is shown on every student page (FR-6.1, UI-4).
    if g.get("user") is not None and request.endpoint and request.endpoint.startswith("student."):
        return {"banner_alerts": container().alerts.list_active()}
    return {}
