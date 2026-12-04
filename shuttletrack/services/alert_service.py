"""AlertService – service alerts for students (UC-08) and delay /
announcement broadcasting by administrators (UC-13). `post_alert` is the
"Post Service Alert" use case included by UC-13 and UC-14."""
from ..errors import ConflictError, NotFoundError, ValidationError
from ..models import ServiceAlert
from ..timeutil import SERVICE_DAY_END, campus_day, campus_to_instant, parse_local_datetime
from ..validation import Validator


class AlertService:
    def __init__(self, alert_repo, route_repo, audit, network, clock):
        self.alert_repo = alert_repo
        self.route_repo = route_repo
        self.audit = audit
        self.network = network
        self.clock = clock

    # ---------------------------------------------------------------- read
    def list_active(self):
        return self.alert_repo.find_active(self.clock.now())

    def active_for_route(self, route_id):
        return self.alert_repo.find_active_for_route(route_id, self.clock.now())

    def list_recent(self):
        return self.alert_repo.find_recent(100)

    def get(self, alert_id):
        alert = self.alert_repo.find_by_id(alert_id)
        if alert is None:
            raise NotFoundError("Alert")
        return alert

    # ---------------------------------------------------------------- write
    def default_expiry(self):
        """End of today's service day; if that has passed, end of the calendar day (BR-8)."""
        now = self.clock.now()
        today = campus_day(now).date
        end = campus_to_instant(today, SERVICE_DAY_END)
        return end if end > now else campus_to_instant(today, 23 * 60 + 59)

    def post_alert(self, route_id, type_, message, admin, delay_minutes=None, expires_at="default"):
        """Included use case "Post Service Alert"."""
        alert = self.alert_repo.create(route_id, type_, delay_minutes, message, self.clock.now(),
                                       self.default_expiry() if expires_at == "default" else expires_at,
                                       admin.id if admin else None)
        self.network.changed()
        return alert

    def _expiry(self, v, form):
        raw = (form.get("expires_at") or "").strip()
        if not raw:
            return None
        try:
            expires = parse_local_datetime(raw)
        except ValueError:
            v.fail("expires_at", "Expiry time is not a valid date and time.")
            return None
        if expires <= self.clock.now():
            v.fail("expires_at", "Expiry time must be in the future.")
        return expires

    def report_delay(self, form, admin):
        """UC-13 / FR-10.1: delay minutes 1–180, a reason and an expiry time."""
        v = (Validator(form).integer("route_id", "Route", lo=1, required=True)
             .integer("delay_minutes", "Delay minutes", lo=1, hi=180, required=True)
             .string("message", "Reason", max_len=500, required=True))
        expires = self._expiry(v, form)
        v.raise_if_invalid()
        route = self.route_repo.find_by_id(int(form["route_id"]))
        if route is None:
            raise ValidationError("Route not found.", fields={"route_id": "Choose an existing route."})
        existing = self.alert_repo.find_active_delay(route.id, self.clock.now())
        if existing and not form.get("replace_existing"):                                           # 3a
            raise ConflictError(f"Route {route.code} already has an active delay. Update it instead?",
                                details={"existing_alert_id": existing.id})
        if existing:
            return self.update(existing.id, form, admin)
        alert = self.post_alert(route.id, ServiceAlert.DELAY, form["message"].strip(), admin,
                                delay_minutes=int(form["delay_minutes"]), expires_at=expires or self.default_expiry())
        self.audit.log(admin, "CREATE", "ALERT", alert.id, {"type": "DELAY", "route": route.code, "minutes": alert.delay_minutes})
        return alert

    def announce(self, form, admin):
        """FR-10.2: general announcement, optionally tied to a route."""
        v = Validator(form).string("message", "Message", max_len=500, required=True).integer("route_id", "Route", lo=1)
        expires = self._expiry(v, form)
        v.raise_if_invalid()
        route_id = int(form["route_id"]) if form.get("route_id") else None
        alert = self.post_alert(route_id, ServiceAlert.INFO, form["message"].strip(), admin, expires_at=expires or self.default_expiry())
        self.audit.log(admin, "CREATE", "ALERT", alert.id, {"type": "INFO"})
        return alert

    def update(self, alert_id, form, admin):
        """FR-10.4: edit an active alert."""
        alert = self.get(alert_id)
        if not alert.is_active(self.clock.now()):
            raise ConflictError("Only active alerts can be edited.")
        data = {"message": form.get("message") or alert.message,
                "delay_minutes": form.get("delay_minutes") or alert.delay_minutes,
                "expires_at": form.get("expires_at")}
        v = Validator(data).string("message", "Message", max_len=500, required=True)
        if alert.is_delay():
            v.integer("delay_minutes", "Delay minutes", lo=1, hi=180, required=True)
        expires = self._expiry(v, data)
        v.raise_if_invalid()
        updated = self.alert_repo.update(alert_id, int(data["delay_minutes"]) if alert.is_delay() else None,
                                         str(data["message"]).strip(), expires or alert.expires_at)
        self.network.changed()
        self.audit.log(admin, "UPDATE", "ALERT", alert_id, {"delay_minutes": updated.delay_minutes})
        return updated

    def end(self, alert_id, admin):
        """FR-10.4: end an alert early. Disruptions end only by re-enabling the route."""
        alert = self.get(alert_id)
        if alert.type == ServiceAlert.DISRUPTION:
            raise ConflictError("Re-enable the route to end a disruption alert.")
        self.alert_repo.end(alert_id, self.clock.now())
        self.network.changed()
        self.audit.log(admin, "END", "ALERT", alert_id)
        return self.get(alert_id)

    def end_disruptions(self, route_id):
        self.alert_repo.end_disruptions(route_id, self.clock.now())
        self.network.changed()
