"""REST/JSON API (SRS §3.3). Read endpoints for routes, stops, schedules,
arrivals and alerts, plus the Route Finder search. Uses the same session
cookie and role checks as the pages; POSTs need the X-CSRF-Token header."""
from flask import Blueprint, g, jsonify, request

from ..timeutil import to_db
from .security import container, login_required

bp = Blueprint("api", __name__)


def alert_json(a):
    return {"id": a.id, "routeId": a.route_id, "routeCode": a.route_code, "type": a.type, "delayMinutes": a.delay_minutes,
            "message": a.message, "startsAt": to_db(a.starts_at), "expiresAt": to_db(a.expires_at)}


@bp.route("/health")
def health():
    return jsonify({"status": "ok"})


@bp.route("/routes")
@login_required
def routes():
    return jsonify({"routes": container().routes.list_for_students(g.user)})


@bp.route("/routes/<int:route_id>")
@login_required
def route_details(route_id):
    d = container().routes.details(route_id, g.user)
    d["alerts"] = [alert_json(a) for a in d["alerts"]]
    return jsonify(d)


@bp.route("/routes/<int:route_id>/schedule")
@login_required
def route_schedule(route_id):
    d = container().schedules.timetable_for(route_id, request.args.get("day"), g.user)
    return jsonify({"route": d["route"].code, "day": d["day_name"], "date": d["date"], "message": d["message"],
                    "warning": d["warning"], "timetable": d["grid"]})


@bp.route("/stops")
@login_required
def stops():
    return jsonify({"stops": [{"id": s.id, "name": s.name, "landmarks": s.landmark_tags} for s in container().stops.all()]})


@bp.route("/stops/<int:stop_id>/arrivals")
@login_required
def arrivals(stop_id):
    return jsonify(container().arrivals.arrivals_at_stop(stop_id))


@bp.route("/finder/search", methods=["POST"])
@login_required
def finder_search():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        body = {}
    r = container().planner.search(body.get("origin"), body.get("destination"), g.user)
    r["origin"] = {"id": r["origin"].id, "name": r["origin"].name}
    if "alerts" in r:
        r["alerts"] = [alert_json(a) for a in r["alerts"]]
    return jsonify(r)


@bp.route("/alerts")
@login_required
def alerts():
    return jsonify({"alerts": [alert_json(a) for a in container().alerts.list_active()]})
