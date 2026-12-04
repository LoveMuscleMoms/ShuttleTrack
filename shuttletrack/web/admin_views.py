"""Controller for the administrator pages (UC-09 – UC-15).

Every view is protected by @admin_required (FR-1.7, BR-1). Views hold no
business rules: they parse the form, call a service and render the result.
"""
from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for

from ..errors import AppError, ConflictError, ValidationError
from ..timeutil import add_days
from .forms import form_dict, route_form
from .security import admin_required, container

bp = Blueprint("admin", __name__)


def _fail(e):
    """Splits an AppError into (field errors, page message)."""
    return (e.fields or {}), e.message


# ------------------------------------------------------------------ dashboard
@bp.route("/")
@admin_required
def dashboard():
    c = container()
    today = c.timetable.today()
    routes = c.routes.list_for_admin()
    alerts = c.alerts.list_active()
    assignments = c.fleet.list_assignments(today.date)
    stats = c.statistics.summary("7d")
    counts = {
        "active": sum(1 for r in routes if r["route"].is_active()),
        "disabled": sum(1 for r in routes if r["route"].is_disabled()),
        "delayed": sum(1 for r in routes if r["delay"]),
        "alerts": len(alerts), "assignments": len(assignments), "active_users": stats["active_users"],
    }
    return render_template("admin/dashboard.html", counts=counts, routes=routes, alerts=alerts,
                           assignments=assignments, today=today, active="dashboard")


# ------------------------------------------------------------------ routes (UC-09, UC-14)
@bp.route("/routes")
@admin_required
def routes():
    return render_template("admin/routes.html", rows=container().routes.list_for_admin(), active="routes")


def _route_form_page(route=None, values=None, errors=None, message=None, status=200):
    c = container()
    if values is None and route is not None:
        values = {"code": route.code, "name": route.name, "color": route.color, "description": route.description or "",
                  "is_loop": route.is_loop, "loop_back_minutes": route.loop_back_minutes() or "",
                  "stops": [{"stop_id": s.stop_id, "minutes_from_prev": s.minutes_from_prev} for s in route.stops]}
    values = values or {"color": "#1D4ED8", "stops": [{"stop_id": "", "minutes_from_prev": ""}] * 2}
    return render_template("admin/route_form.html", route=route, values=values, errors=errors or {}, message=message,
                           all_stops=c.stops.all(), active="routes"), status


@bp.route("/routes/new", methods=["GET", "POST"])
@admin_required
def route_new():
    if request.method == "POST":
        data = route_form(request.form)
        try:
            route = container().routes.create(data, g.user)
            flash(f"Route {route.code} saved.", "success")
            return redirect(url_for("admin.routes"))
        except ValidationError as e:
            return _route_form_page(values=data, errors=e.fields, message=e.message, status=400)
    return _route_form_page()


@bp.route("/routes/<int:route_id>/edit", methods=["GET", "POST"])
@admin_required
def route_edit(route_id):
    c = container()
    route = c.routes.get(route_id)
    if request.method == "POST":
        data = route_form(request.form)
        try:
            c.routes.update(route_id, data, g.user)
            flash(f"Route {data['code'].upper()} saved.", "success")
            return redirect(url_for("admin.routes"))
        except ValidationError as e:
            return _route_form_page(route, data, e.fields, e.message, 400)
    return _route_form_page(route)


@bp.route("/routes/<int:route_id>/delete", methods=["GET", "POST"])
@admin_required
def route_delete(route_id):
    """FR-7.3: confirmation lists the schedules and assignments that will also be deleted."""
    c = container()
    preview = c.routes.delete_preview(route_id)
    if request.method == "POST":
        c.routes.delete(route_id, g.user, confirmed=request.form.get("confirm") == "yes")
        flash(f"Route {preview['route'].code} deleted.", "success")
        return redirect(url_for("admin.routes"))
    return render_template("admin/route_delete.html", p=preview, active="routes")


@bp.route("/routes/<int:route_id>/disable", methods=["GET", "POST"])
@admin_required
def route_disable(route_id):
    """UC-14: three actions – Disable, enter reason, Confirm (NFR-SA-3)."""
    c = container()
    route = c.routes.get(route_id)
    errors, message = {}, None
    if request.method == "POST":
        try:
            c.routes.disable(route_id, form_dict(request.form), g.user)
            flash(f"Route {route.code} disabled. Students now see it as Not in service.", "success")
            return redirect(url_for("admin.routes"))
        except (ValidationError, ConflictError) as e:
            errors, message = _fail(e)
    return render_template("admin/route_disable.html", route=route, errors=errors, message=message,
                           values=request.form, active="routes"), (400 if errors or message else 200)


@bp.route("/routes/<int:route_id>/enable", methods=["POST"])
@admin_required
def route_enable(route_id):
    try:
        route = container().routes.enable(route_id, g.user)
        flash(f"Route {route.code} re-enabled.", "success")
    except ConflictError as e:
        flash(e.message, "error")
    return redirect(url_for("admin.routes"))


# ------------------------------------------------------------------ stops (UC-10)
@bp.route("/stops")
@admin_required
def stops():
    return render_template("admin/stops.html", rows=container().stops.list(), active="stops")


def _stop_form_page(stop=None, values=None, errors=None, message=None, status=200):
    if values is None and stop is not None:
        values = {"name": stop.name, "description": stop.description or "", "latitude": stop.latitude or "",
                  "longitude": stop.longitude or "", "landmark_tags": ", ".join(stop.landmark_tags)}
    return render_template("admin/stop_form.html", stop=stop, values=values or {}, errors=errors or {},
                           message=message, active="stops"), status


@bp.route("/stops/new", methods=["GET", "POST"])
@admin_required
def stop_new():
    if request.method == "POST":
        data = form_dict(request.form)
        try:
            stop = container().stops.create(data, g.user)
            flash(f"Stop “{stop.name}” saved.", "success")
            return redirect(url_for("admin.stops"))
        except ValidationError as e:
            return _stop_form_page(None, data, e.fields, e.message, 400)
    return _stop_form_page()


@bp.route("/stops/<int:stop_id>/edit", methods=["GET", "POST"])
@admin_required
def stop_edit(stop_id):
    c = container()
    stop = c.stops.get(stop_id)
    if request.method == "POST":
        data = form_dict(request.form)
        try:
            c.stops.update(stop_id, data, g.user)
            flash("Stop saved.", "success")
            return redirect(url_for("admin.stops"))
        except ValidationError as e:
            return _stop_form_page(stop, data, e.fields, e.message, 400)
    return _stop_form_page(stop)


@bp.route("/stops/<int:stop_id>/delete", methods=["GET", "POST"])
@admin_required
def stop_delete(stop_id):
    c = container()
    stop = c.stops.get(stop_id)
    used_by = c.stops.routes_using(stop_id)
    if request.method == "POST":
        try:
            c.stops.delete(stop_id, g.user)
            flash(f"Stop “{stop.name}” deleted.", "success")
            return redirect(url_for("admin.stops"))
        except ConflictError as e:
            flash(e.message, "error")
            return redirect(url_for("admin.stops"))
    return render_template("admin/stop_delete.html", stop=stop, used_by=used_by, active="stops")


# ------------------------------------------------------------------ schedules (UC-11)
@bp.route("/schedules")
@admin_required
def schedules():
    c = container()
    route_id = request.args.get("route", type=int)
    return render_template("admin/schedules.html", schedules=c.schedules.list(route_id), routes=c.route_repo.find_all(),
                           route_id=route_id, active="schedules")


def _schedule_defaults():
    today = container().timetable.today().date
    return {"days_of_week": ["1", "2", "3", "4", "5"], "effective_from": today, "effective_to": add_days(today, 120),
            "mode": "generate", "first": "07:00", "last": "22:00", "frequency": "30"}


@bp.route("/schedules/new", methods=["GET", "POST"])
@bp.route("/schedules/<int:schedule_id>/edit", methods=["GET", "POST"])
@admin_required
def schedule_form(schedule_id=None):
    """Create (or edit) a schedule: Preview → Save draft. Editing a published
    schedule saves a new draft (FR-8.5)."""
    c = container()
    existing = c.schedules.get(schedule_id) if schedule_id else None
    errors, message, preview = {}, None, None
    if request.method == "POST":
        values = form_dict(request.form, "days_of_week")
        if existing:
            values["route_id"] = str(existing.route_id)
        try:
            if request.form.get("action") == "preview":
                preview = c.schedules.preview(values)
            elif existing:
                s, new_draft = c.schedules.update(existing.id, values, g.user)
                flash("Saved as a new draft – the published version stays visible until you publish this one."
                      if new_draft else "Draft saved.", "success")
                return redirect(url_for("admin.schedule_detail", schedule_id=s.id))
            else:
                s = c.schedules.create_draft(values, g.user)
                flash("Draft saved. Students will not see it until you publish it.", "success")
                return redirect(url_for("admin.schedule_detail", schedule_id=s.id))
        except ValidationError as e:
            errors, message = _fail(e)
    elif existing:
        values = {"route_id": str(existing.route_id), "days_of_week": [str(d) for d in existing.days_of_week],
                  "effective_from": existing.effective_from, "effective_to": existing.effective_to,
                  "mode": "list", "trips": " ".join(existing.trips)}
    else:
        values = {**_schedule_defaults(), "route_id": request.args.get("route", "")}
    return render_template("admin/schedule_form.html", existing=existing, values=values, errors=errors, message=message,
                           preview=preview, routes=c.route_repo.find_all(), active="schedules"), (400 if errors else 200)


@bp.route("/schedules/<int:schedule_id>")
@admin_required
def schedule_detail(schedule_id):
    c = container()
    s = c.schedules.get(schedule_id)
    route = c.routes.get(s.route_id)
    from ..services.timetable_service import TimetableService
    return render_template("admin/schedule_detail.html", s=s, route=route, grid=TimetableService.grid(route, s),
                           active="schedules")


@bp.route("/schedules/<int:schedule_id>/publish", methods=["POST"])
@admin_required
def schedule_publish(schedule_id):
    try:
        _, warning = container().schedules.publish(schedule_id, g.user)
        flash("Schedule published. Students can see it now.", "success")
        if warning:
            flash(warning, "warning")
    except ConflictError as e:
        flash(e.message, "error")
    return redirect(url_for("admin.schedule_detail", schedule_id=schedule_id))


@bp.route("/schedules/<int:schedule_id>/delete", methods=["POST"])
@admin_required
def schedule_delete(schedule_id):
    try:
        container().schedules.delete(schedule_id, g.user)
        flash("Draft deleted.", "success")
        return redirect(url_for("admin.schedules"))
    except ConflictError as e:
        flash(e.message, "error")
        return redirect(url_for("admin.schedule_detail", schedule_id=schedule_id))


# ------------------------------------------------------------------ shuttles, drivers, assignments (UC-12)
@bp.route("/fleet", methods=["GET"])
@admin_required
def fleet():
    c = container()
    day = request.args.get("date") or c.timetable.today().date
    return render_template("admin/fleet.html", day=day, assignments=c.fleet.list_assignments(day),
                           shuttles=c.fleet.list_shuttles(), drivers=c.fleet.list_drivers(), routes=c.route_repo.find_all(),
                           errors={}, values={"service_date": day}, form=None, message=None, active="fleet")


@bp.route("/fleet/<kind>", methods=["POST"])
@admin_required
def fleet_save(kind):
    c = container()
    data = form_dict(request.form)
    try:
        if kind == "assignment":
            a = c.fleet.create_assignment(data, g.user)
            flash(f"Assignment saved: {a.vehicle_no} / {a.driver_name} on Route {a.route_code}.", "success")
            return redirect(url_for("admin.fleet", date=a.service_date))
        if kind == "shuttle":
            if data.get("id"):
                c.fleet.update_shuttle(int(data["id"]), data, g.user)
            else:
                c.fleet.create_shuttle(data, g.user)
            flash("Shuttle saved.", "success")
        elif kind == "driver":
            if data.get("id"):
                c.fleet.update_driver(int(data["id"]), data, g.user)
            else:
                c.fleet.create_driver(data, g.user)
            flash("Driver saved.", "success")
        elif kind == "assignment-delete":
            c.fleet.delete_assignment(int(data["id"]), g.user)
            flash("Assignment removed.", "success")
        return redirect(url_for("admin.fleet", date=data.get("date") or None))
    except AppError as e:
        day = data.get("service_date") or data.get("date") or c.timetable.today().date
        return render_template("admin/fleet.html", day=day, assignments=c.fleet.list_assignments(day),
                               shuttles=c.fleet.list_shuttles(), drivers=c.fleet.list_drivers(),
                               routes=c.route_repo.find_all(), errors=e.fields, values=data, form=kind,
                               message=e.message, active="fleet"), e.status


# ------------------------------------------------------------------ alerts (UC-13)
@bp.route("/alerts", methods=["GET", "POST"])
@admin_required
def alerts():
    c = container()
    errors, message, form, values, existing_id = {}, None, None, {}, None
    if request.method == "POST":
        form = request.form.get("form")
        values = form_dict(request.form)
        try:
            if form == "delay":
                a = c.alerts.report_delay(values, g.user)
                flash(f"Delay broadcast on Route {a.route_code}. Students will see it within 60 seconds.", "success")
            else:
                c.alerts.announce(values, g.user)
                flash("Announcement posted.", "success")
            return redirect(url_for("admin.alerts"))
        except ConflictError as e:
            message, existing_id = e.message, e.details.get("existing_alert_id")
        except ValidationError as e:
            errors, message = _fail(e)
    return render_template("admin/alerts.html", active_alerts=c.alerts.list_active(), recent=c.alerts.list_recent(),
                           routes=c.route_repo.find_all(), errors=errors, message=message, form=form, values=values,
                           existing_id=existing_id, now=c.clock.now(), active="alerts"), (400 if message else 200)


@bp.route("/alerts/<int:alert_id>/edit", methods=["GET", "POST"])
@admin_required
def alert_edit(alert_id):
    c = container()
    alert = c.alerts.get(alert_id)
    errors, message = {}, None
    if request.method == "POST":
        try:
            c.alerts.update(alert_id, form_dict(request.form), g.user)
            flash("Alert updated.", "success")
            return redirect(url_for("admin.alerts"))
        except (ValidationError, ConflictError) as e:
            errors, message = _fail(e)
    return render_template("admin/alert_edit.html", alert=alert, errors=errors, message=message, active="alerts")


@bp.route("/alerts/<int:alert_id>/end", methods=["POST"])
@admin_required
def alert_end(alert_id):
    try:
        container().alerts.end(alert_id, g.user)
        flash("Alert ended. Students stop seeing it within 60 seconds.", "success")
    except ConflictError as e:
        flash(e.message, "error")
    return redirect(url_for("admin.alerts"))


# ------------------------------------------------------------------ statistics (UC-15)
@bp.route("/statistics")
@admin_required
def statistics():
    c = container()
    period = request.args.get("period", "7d")
    try:
        s = c.statistics.summary(period, request.args.get("start"), request.args.get("end"))
        errors = {}
    except ValidationError as e:
        s, errors = c.statistics.summary("7d"), e.fields
    return render_template("admin/statistics.html", s=s, errors=errors, args=request.args, active="statistics"), (400 if errors else 200)


@bp.route("/statistics.csv")
@admin_required
def statistics_csv():
    body = container().statistics.csv(request.args.get("period", "7d"), request.args.get("start"), request.args.get("end"))
    return Response(body, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=shuttletrack-statistics.csv"})


@bp.route("/audit")
@admin_required
def audit():
    return render_template("admin/audit.html", entries=container().audit_repo.find_recent(200), active="audit")
