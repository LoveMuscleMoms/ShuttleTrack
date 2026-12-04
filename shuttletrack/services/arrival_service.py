"""ArrivalService – estimated arrival times at a stop (UC-06).

Implements the decision table in SRS Table 2:
  R1 route disabled                          → "Not in service", no time
  R2 no published schedule today             → "No service today"
  R3 schedule, but no remaining trip today   → "No more arrivals today" + tomorrow's first trip
  R4 remaining trips, no active delay        → "On schedule", scheduled time
  R5 remaining trips, active delay of n min  → "Delayed +n min", scheduled + n
"""
from ..errors import NotFoundError
from ..timeutil import fmt12

NOT_IN_SERVICE, NO_SERVICE_TODAY, NO_MORE_TODAY, ON_SCHEDULE, DELAYED = (
    "NOT_IN_SERVICE", "NO_SERVICE_TODAY", "NO_MORE_TODAY", "ON_SCHEDULE", "DELAYED")
ARRIVALS_PER_ROUTE = 3                                                                    # FR-4.1
ESTIMATE_NOTE = "Times are estimates based on the schedule, not live vehicle positions."  # FR-4.4, NFR-SA-1


class ArrivalService:
    def __init__(self, route_repo, stop_repo, alert_repo, timetable, clock):
        self.route_repo = route_repo
        self.stop_repo = stop_repo
        self.alert_repo = alert_repo
        self.timetable = timetable
        self.clock = clock

    def delays_by_route(self):
        """route_id → delay minutes of its active DELAY alert (FR-4.2)."""
        out = {}
        for a in self.alert_repo.find_active(self.clock.now()):
            if a.is_delay() and a.route_id:
                out[a.route_id] = max(out.get(a.route_id, 0), a.delay_minutes)
        return out

    def evaluate(self, route, stop_id, today, schedule, delay):
        """Applies the decision table to one route at one stop."""
        if route.is_disabled():                                                                    # R1
            return {"status": NOT_IN_SERVICE, "label": "Not in service", "reason": route.disabled_reason, "arrivals": []}
        if schedule is None:                                                                       # R2
            return {"status": NO_SERVICE_TODAY, "label": "No service today", "arrivals": []}
        remaining = [(m, m + delay) for m in self.timetable.times_at_stop(route, schedule, stop_id) if m + delay >= today.minutes]
        if not remaining:                                                                          # R3
            return {"status": NO_MORE_TODAY, "label": "No more arrivals today", "arrivals": [],
                    "next_service": self.timetable.first_time_on_following_days(route, stop_id, today.date)}
        return {                                                                                   # R4 / R5
            "status": DELAYED if delay else ON_SCHEDULE,
            "label": f"Delayed +{delay} min" if delay else "On schedule",
            "delay_minutes": delay,
            "arrivals": [{"scheduled": fmt12(s), "estimated": fmt12(e), "minutes_away": e - today.minutes}
                         for s, e in remaining[:ARRIVALS_PER_ROUTE]],
        }

    def arrivals_at_stop(self, stop_id):
        """UC-06: next estimated arrivals of every route serving the stop."""
        stop = self.stop_repo.find_by_id(stop_id)
        if stop is None:
            raise NotFoundError("Stop")
        today = self.timetable.today()
        schedules = self.timetable.published_by_route(today.date, today.dow)
        delays = self.delays_by_route()
        results = []
        for route in self.route_repo.find_all():
            if route.serves_stop(stop_id):
                ev = self.evaluate(route, stop_id, today, schedules.get(route.id), delays.get(route.id, 0))
                results.append({"route": {"id": route.id, "code": route.code, "name": route.name, "color": route.color}, **ev})
        return {"stop": {"id": stop.id, "name": stop.name}, "note": ESTIMATE_NOTE, "as_of": fmt12(today.minutes),
                "refresh_seconds": 60, "routes": results}
