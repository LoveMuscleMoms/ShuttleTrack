"""ScheduleService – student timetables (UC-05) and schedule creation and
publishing (UC-11; FR-8.1 – FR-8.5).

State machine:  DRAFT --publish--> PUBLISHED --(replacement published)--> ARCHIVED
Editing a PUBLISHED schedule saves a new DRAFT that replaces it on publish.
"""
from ..errors import ConflictError, NotFoundError, ValidationError
from ..models import Schedule
from ..timeutil import WEEKDAYS, add_days, dow_of
from ..validation import TIME_RE, Validator
from .timetable_service import TimetableService


class ScheduleService:
    def __init__(self, db, schedule_repo, route_repo, timetable, audit, network, clock):
        self.db = db
        self.schedule_repo = schedule_repo
        self.route_repo = route_repo
        self.timetable = timetable
        self.audit = audit
        self.network = network
        self.clock = clock

    # ================================================================ student
    def timetable_for(self, route_id, day, user):
        """UC-05: published timetable of a route for today or another weekday."""
        route = self.route_repo.find_by_id(route_id)
        if route is None:
            raise NotFoundError("Route")
        today = self.timetable.today()
        dow = today.dow
        if day not in (None, ""):
            try:
                dow = int(day)
                if not 0 <= dow <= 6:
                    raise ValueError
            except ValueError:
                raise ValidationError("Choose a day of the week.", fields={"day": "Choose a day of the week."})
        offset = (dow - today.dow) % 7                                   # next occurrence of that weekday
        date_str = add_days(today.date, offset)
        schedule = self.timetable.published_by_route(date_str, dow_of(date_str)).get(route.id)
        self.audit.usage(user, "SCHEDULE_VIEW", route_id=route.id)
        result = {"route": route, "day": dow, "day_name": WEEKDAYS[dow], "date": date_str, "is_today": offset == 0,
                  "warning": f"Not in service – {route.disabled_reason}" if route.is_disabled() else None,   # 4b
                  "schedule": schedule, "grid": None, "message": None}
        if schedule is None:
            result["message"] = f"No service on {WEEKDAYS[dow]}"                                       # 4a
        else:
            result["grid"] = TimetableService.grid(route, schedule, today.minutes if offset == 0 else None)
        return result

    # ================================================================ admin
    def list(self, route_id=None):
        return self.schedule_repo.find_all(route_id)

    def get(self, schedule_id):
        s = self.schedule_repo.find_by_id(schedule_id)
        if s is None:
            raise NotFoundError("Schedule")
        return s

    def validate(self, form):
        """Validates the form and resolves the trip list (typed or generated)."""
        v = (Validator(form).integer("route_id", "Route", lo=1, required=True)
             .date("effective_from", "Effective from", required=True)
             .date("effective_to", "Effective to", required=True))
        try:
            days = sorted({int(d) for d in form.get("days_of_week") or []})
        except ValueError:
            days = []
        if not days or any(d < 0 or d > 6 for d in days):
            v.fail("days_of_week", "Choose at least one day of operation.")
        if v.ok and form["effective_to"] < form["effective_from"]:
            v.fail("effective_to", "End date must not be before the start date.")

        trips = []
        if form.get("mode") == "generate":                                                         # FR-8.2
            g = Validator(form).time("first", "First departure", required=True).time("last", "Last departure", required=True) \
                .integer("frequency", "Frequency (minutes)", lo=5, hi=240, required=True)          # 3a
            if "first" not in g.errors and "last" not in g.errors and form["last"] < form["first"]:
                g.fail("last", "Last departure must not be earlier than the first.")
            for k, msg in g.errors.items():
                v.fail(k, msg)
            if g.ok:
                trips = TimetableService.generate_trips(form["first"], form["last"], int(form["frequency"]))
        else:
            raw = form.get("trips") or ""
            items = raw if isinstance(raw, list) else raw.replace(",", " ").split()
            trips = [t.strip()[:5] for t in items if t.strip()]
            if any(not TIME_RE.match(t) for t in trips):
                v.fail("trips", "Every trip time must be HH:MM (24-hour).")
            elif not trips:
                v.fail("trips", "Enter at least one trip departure time.")
        v.raise_if_invalid()
        route = self.route_repo.find_by_id(int(form["route_id"]))
        if route is None:
            raise ValidationError("Route not found.", fields={"route_id": "Choose an existing route."})
        if len(route.stops) < 2:
            raise ValidationError("The route needs at least two stops.", fields={"route_id": "Route has fewer than two stops."})
        return route, {"route_id": route.id, "days_of_week": days, "effective_from": form["effective_from"],
                       "effective_to": form["effective_to"], "trips": sorted(set(trips))}

    def preview(self, form):
        """UC-11 step 4: preview timetable with times at every stop, without saving."""
        route, data = self.validate(form)
        s = Schedule(0, route.id, data["days_of_week"], data["effective_from"], data["effective_to"], Schedule.DRAFT,
                     trips=data["trips"])
        return {"route": route, "trip_count": len(data["trips"]), "grid": TimetableService.grid(route, s)}

    def create_draft(self, form, admin, replaces=None):
        """UC-11 step 5."""
        _, data = self.validate(form)
        s = self.schedule_repo.create(data, self.clock.now(), admin.id if admin else None, replaces)
        self.audit.log(admin, "CREATE", "SCHEDULE", s.id, {"route_id": s.route_id, "trips": len(s.trips), "replaces": replaces})
        return s

    def update(self, schedule_id, form, admin):
        """Edits a draft in place; editing a published schedule saves a new draft (FR-8.5).
        Returns (schedule, created_new_draft)."""
        existing = self.get(schedule_id)
        form = {**form, "route_id": existing.route_id}
        if existing.status == Schedule.ARCHIVED:
            raise ConflictError("Archived schedules cannot be edited.")
        if existing.status == Schedule.PUBLISHED:
            return self.create_draft(form, admin, replaces=existing.id), True
        _, data = self.validate(form)
        s = self.schedule_repo.update(schedule_id, data)
        self.audit.log(admin, "UPDATE", "SCHEDULE", schedule_id, {"trips": len(s.trips)})
        return s, False

    def publish(self, schedule_id, admin):
        """UC-11 steps 6–8 with the overlap check of FR-8.4. Returns (schedule, warning)."""
        draft = self.get(schedule_id)
        if draft.status != Schedule.DRAFT:
            raise ConflictError("Only draft schedules can be published.")
        conflict = next((p for p in self.schedule_repo.find_published_by_route(draft.route_id)
                         if p.id != draft.replaces_schedule_id and draft.overlaps(p)), None)
        if conflict:                                                                                 # 7a
            raise ConflictError(
                f"This schedule overlaps published schedule #{conflict.id} "
                f"({conflict.effective_from} to {conflict.effective_to}) for the same route.",
                details={"conflicting_schedule_id": conflict.id})
        with self.db.transaction():
            if draft.replaces_schedule_id:
                self.schedule_repo.set_status(draft.replaces_schedule_id, Schedule.ARCHIVED)
            self.schedule_repo.set_status(schedule_id, Schedule.PUBLISHED, self.clock.now())
        self.network.changed()
        self.audit.log(admin, "PUBLISH", "SCHEDULE", schedule_id, {"route_id": draft.route_id, "replaced": draft.replaces_schedule_id})
        route = self.route_repo.find_by_id(draft.route_id)
        warning = "Published, but it will not be used until the route is re-enabled." if route.is_disabled() else None  # 8a
        return self.get(schedule_id), warning

    def delete(self, schedule_id, admin):
        s = self.get(schedule_id)
        if s.status == Schedule.PUBLISHED:
            raise ConflictError("A published schedule cannot be deleted; publish a replacement instead.")
        self.schedule_repo.delete(schedule_id)
        self.audit.log(admin, "DELETE", "SCHEDULE", schedule_id)
