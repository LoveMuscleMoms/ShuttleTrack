"""RouteService – student route views (UC-03, UC-04) and administrator route
management (UC-09) including disabling / re-enabling (UC-14)."""
import re

from ..errors import ConflictError, NotFoundError, ValidationError
from ..models import Route, ServiceAlert
from ..timeutil import WEEKDAYS, fmt12, parse_local_datetime
from ..validation import Validator

CODE_RE = re.compile(r"^[A-Za-z0-9-]{1,10}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class RouteService:
    def __init__(self, db, route_repo, stop_repo, assignment_repo, alert_service, arrivals, timetable, audit, network, clock):
        self.db = db
        self.route_repo = route_repo
        self.stop_repo = stop_repo
        self.assignment_repo = assignment_repo
        self.alerts = alert_service
        self.arrivals = arrivals
        self.timetable = timetable
        self.audit = audit
        self.network = network
        self.clock = clock

    # ================================================================ student
    def summary(self, route, today, schedule, delay):
        """Status label and next departure for the route list (UC-03 steps 3–4)."""
        base = {"id": route.id, "code": route.code, "name": route.name, "color": route.color,
                "description": route.description, "stop_count": len(route.stops)}
        if route.is_disabled():
            return {**base, "status": "NOT_IN_SERVICE", "status_label": "Not in service", "reason": route.disabled_reason,
                    "next_departure": None, "next_label": None}
        status = ({"status": "DELAYED", "status_label": f"Delayed +{delay} min"} if delay
                  else {"status": "ACTIVE", "status_label": "Active"})
        if schedule is None:                                                                         # 3a
            return {**base, **status, "next_departure": None, "next_label": "No service today"}
        first_stop = route.stops[0].stop_id
        upcoming = [m for m in self.timetable.times_at_stop(route, schedule, first_stop) if m + delay >= today.minutes]
        if not upcoming:                                                                             # 3b
            nxt = self.timetable.first_time_on_following_days(route, first_stop, today.date)
            when = "tomorrow" if nxt and nxt["is_tomorrow"] else (f"on {WEEKDAYS[nxt['dow']]}" if nxt else "")
            label = f"Service ended – first trip {when} at {nxt['label']}" if nxt else "Service ended"
            return {**base, **status, "next_departure": None, "next_label": label}
        nxt = fmt12(upcoming[0] + delay)
        return {**base, **status, "delay_minutes": delay, "next_departure": nxt, "next_label": f"Next departure {nxt}"}

    def list_for_students(self, user):
        """UC-03: all routes with status and next departure, disabled routes last."""
        today = self.timetable.today()
        schedules = self.timetable.published_by_route(today.date, today.dow)
        delays = self.arrivals.delays_by_route()
        out = [self.summary(r, today, schedules.get(r.id), delays.get(r.id, 0)) for r in self.route_repo.find_all()]
        self.audit.usage(user, "ROUTE_LIST_VIEW")
        return out

    def details(self, route_id, user):
        """UC-04: ordered stops with cumulative time and the next time at each stop."""
        route = self.get(route_id)
        today = self.timetable.today()
        schedule = self.timetable.published_by_route(today.date, today.dow).get(route.id)
        delay = self.arrivals.delays_by_route().get(route.id, 0)
        cum = route.cumulative_minutes()
        stops = []
        for s in route.stops:
            row = {"stop_id": s.stop_id, "stop_name": s.stop_name, "sequence_no": s.sequence_no,
                   "minutes_from_prev": 0 if s.sequence_no == 1 else s.minutes_from_prev, "cumulative": cum[s.stop_id],
                   "next_scheduled": None, "next_estimated": None}
            if route.is_active() and schedule:                                                       # 2a / 3a hide times
                nxt = next((m for m in self.timetable.times_at_stop(route, schedule, s.stop_id) if m + delay >= today.minutes), None)
                if nxt is not None:
                    row["next_scheduled"], row["next_estimated"] = fmt12(nxt), fmt12(nxt + delay)
            stops.append(row)
        self.audit.usage(user, "ROUTE_VIEW", route_id=route.id)
        return {**self.summary(route, today, schedule, delay), "is_loop": route.is_loop,
                "loop_back_minutes": route.loop_back_minutes(), "has_service_today": schedule is not None,
                "stops": stops, "alerts": self.alerts.active_for_route(route.id)}

    def routes_for_stop(self, stop_id):
        """FR-2.4: routes that serve a stop."""
        return self.stop_repo.find_routes_using_stop(stop_id)

    # ================================================================ admin
    def get(self, route_id):
        route = self.route_repo.find_by_id(route_id)
        if route is None:
            raise NotFoundError("Route")
        return route

    def list_for_admin(self):
        """Admin route list with today's shuttle/driver and delay (wireframe Figure 2b)."""
        today = self.timetable.today()
        assignments = self.assignment_repo.find_by_date(today.date)
        delays = self.arrivals.delays_by_route()
        out = []
        for r in self.route_repo.find_all():
            mine = [a for a in assignments if a.route_id == r.id]
            current = next((a for a in mine if a.covers(today.minutes)), mine[0] if mine else None)
            out.append({"route": r, "delay": delays.get(r.id, 0), "assignment": current})
        return out

    def validate(self, form, exclude_id=None):
        """UC-09 step 6: required fields, unique code, at least 2 stops, travel minutes 1–120."""
        v = (Validator(form).string("name", "Route name", max_len=80, required=True)
             .string("code", "Route code", max_len=10, required=True)
             .string("description", "Description", max_len=255))
        code = (form.get("code") or "").strip().upper()
        if code and not CODE_RE.match(code):
            v.fail("code", "Route code may contain only letters, digits and dashes.")
        color = (form.get("color") or "#1D4ED8").strip()
        if not COLOR_RE.match(color):
            v.fail("color", "Color must be a hex value such as #1D4ED8.")
        is_loop = bool(form.get("is_loop"))
        stops = form.get("stops") or []
        if len(stops) < 2:
            v.fail("stops", "A route needs at least two stops.")                                       # 6b
        seen = set()
        for i, s in enumerate(stops, start=1):
            try:
                sid = int(s.get("stop_id"))
            except (TypeError, ValueError):
                v.fail("stops", f"Stop {i}: choose a stop.")
                continue
            if sid in seen:
                v.fail("stops", f"Stop {i}: each stop may appear only once.")
            seen.add(sid)
            if i > 1:
                try:
                    minutes = int(s.get("minutes_from_prev"))
                    if not 1 <= minutes <= 120:
                        raise ValueError
                except (TypeError, ValueError):
                    v.fail("stops", f"Stop {i}: travel minutes must be 1–120.")
        if is_loop:
            v.integer("loop_back_minutes", "Minutes back to the first stop", lo=1, hi=120, required=True)
        v.raise_if_invalid()
        for s in stops:
            if self.stop_repo.find_by_id(int(s["stop_id"])) is None:
                raise ValidationError("A selected stop no longer exists.", fields={"stops": "A selected stop no longer exists."})
        existing = self.route_repo.find_by_code(code)
        if existing and existing.id != exclude_id:
            raise ValidationError("Route code already exists.", fields={"code": "Route code already exists."})  # 6a
        loop_back = int(form["loop_back_minutes"]) if is_loop else 0
        return {"code": code, "name": form["name"].strip(), "color": color.upper(),
                "description": (form.get("description") or "").strip() or None, "is_loop": is_loop,
                "stops": [{"stop_id": int(s["stop_id"]), "minutes_from_prev": loop_back if i == 0 else int(s["minutes_from_prev"])}
                          for i, s in enumerate(stops)]}

    def create(self, form, admin):
        data = self.validate(form)
        route = self.route_repo.create(data)
        self.network.changed()
        self.audit.log(admin, "CREATE", "ROUTE", route.id, {"code": route.code, "stops": len(data["stops"])})
        return route

    def update(self, route_id, form, admin):
        """UC-09 2a; includes adding, removing and re-ordering stops (FR-7.2)."""
        self.get(route_id)
        route = self.route_repo.update(route_id, self.validate(form, exclude_id=route_id))
        self.network.changed()
        self.audit.log(admin, "UPDATE", "ROUTE", route_id, {"code": route.code})
        return route

    def delete_preview(self, route_id):
        """FR-7.3: the schedules, assignments and alerts that would also be deleted."""
        route = self.get(route_id)
        return {"route": route, **self.route_repo.dependants(route_id)}

    def delete(self, route_id, admin, confirmed=False):
        preview = self.delete_preview(route_id)
        if not confirmed:
            raise ConflictError("Deletion must be confirmed.")
        self.route_repo.delete(route_id)
        self.network.changed()
        self.audit.log(admin, "DELETE", "ROUTE", route_id, {"code": preview["route"].code, "schedules": preview["schedules"],
                                                            "assignments": preview["assignments"]})
        return preview

    def disable(self, route_id, form, admin):
        """UC-14: mandatory reason; posts a Disruption alert and removes the route
        from Route Finder results (FR-11.1, FR-11.2)."""
        route = self.get(route_id)
        v = Validator(form).string("reason", "Reason", max_len=255)
        if not v.has("reason"):
            v.fail("reason", "A reason is required.")                                                     # 3a
        restore = None
        if (form.get("expected_restore_at") or "").strip():
            try:
                restore = parse_local_datetime(form["expected_restore_at"].strip())
                if restore <= self.clock.now():
                    v.fail("expected_restore_at", "Expected restoration time must be in the future.")
            except ValueError:
                v.fail("expected_restore_at", "Expected restoration time is not a valid date and time.")
        v.raise_if_invalid()
        if route.is_disabled():
            raise ConflictError("This route is already disabled.")
        reason = form["reason"].strip()
        with self.db.transaction():
            self.route_repo.set_status(route_id, Route.DISABLED, reason, restore)
            alert = self.alerts.post_alert(route_id, ServiceAlert.DISRUPTION, f"Route {route.code} is not in service: {reason}",
                                           admin, expires_at=None)
        self.network.changed()
        self.audit.log(admin, "DISABLE", "ROUTE", route_id, {"reason": reason})
        return self.get(route_id), alert

    def enable(self, route_id, admin):
        """UC-14 1a: re-enable and end the Disruption alert (FR-11.3)."""
        route = self.get(route_id)
        if route.is_active():
            raise ConflictError("This route is already active.")
        with self.db.transaction():
            self.route_repo.set_status(route_id, Route.ACTIVE)
            self.alerts.end_disruptions(route_id)
        self.network.changed()
        self.audit.log(admin, "ENABLE", "ROUTE", route_id)
        return self.get(route_id)
