"""TripPlannerService – UC-07 Find Route.

Resolves the destination, builds (or reuses) the graph of eligible routes,
runs Dijkstra through RouteFinder ("Compute Shortest Path") and then attaches
real departure times, transfer waits and delays to each leg.
"""
from ..errors import ValidationError
from ..routefinder.route_finder import RouteFinder
from ..timeutil import WEEKDAYS, fmt12

ESTIMATE_NOTE = "Times are estimates based on the schedule, not live vehicle positions."


class NetworkCache:
    """Keeps the Route Finder graph between requests. Admin changes that can
    affect it call `changed()` and the graph is rebuilt on the next search
    (SRS B.2). The campus date is part of the key, so it refreshes daily."""

    def __init__(self):
        self.version = 0
        self._entry = None

    def changed(self):
        self.version += 1

    def get(self, key):
        if self._entry and self._entry[0] == (key, self.version):
            return self._entry[1]
        return None

    def put(self, key, value):
        self._entry = ((key, self.version), value)


class TripPlannerService:
    def __init__(self, route_repo, stop_repo, alert_service, arrivals, timetable, audit, network, clock, transfer_penalty):
        self.route_repo = route_repo
        self.stop_repo = stop_repo
        self.alerts = alert_service
        self.arrivals = arrivals
        self.timetable = timetable
        self.audit = audit
        self.network = network
        self.clock = clock
        self.transfer_penalty = transfer_penalty

    def options(self):
        """Selector contents for UC-07 step 2: stops and landmarks."""
        return {"stops": self.stop_repo.find_all(), "landmarks": self.stop_repo.find_landmarks()}

    def _finder_for_today(self, today):
        """Graph of ACTIVE routes with a published schedule today (FR-5.4, BR-5)."""
        cached = self.network.get(today.date)
        if cached:
            return cached
        schedules = self.timetable.published_by_route(today.date, today.dow)
        eligible = [r for r in self.route_repo.find_all(active_only=True) if r.id in schedules]
        finder = RouteFinder(self.transfer_penalty).build([
            {"id": r.id, "code": r.code, "name": r.name, "color": r.color, "is_loop": r.is_loop,
             "stops": [{"stop_id": s.stop_id, "stop_name": s.stop_name, "minutes_from_prev": s.minutes_from_prev} for s in r.stops]}
            for r in eligible])
        value = (finder, {r.id: r for r in eligible}, schedules)
        self.network.put(today.date, value)
        return value

    def _resolve_destination(self, destination):
        """'stop:12' or 'landmark:Walmart' → (label, [stops])."""
        if not isinstance(destination, str):
            return None
        kind, _, value = destination.partition(":")
        if kind == "stop" and value.isdigit():
            stop = self.stop_repo.find_by_id(int(value))
            return (stop.name, [stop]) if stop else None
        if kind == "landmark" and value:
            stops = self.stop_repo.find_by_landmark(value)
            return (value, stops) if stops else None
        return None

    def search(self, origin_stop_id, destination, user):
        # Step 4 – validation (FR-5.7)
        errors = {}
        origin = self.stop_repo.find_by_id(int(origin_stop_id)) if str(origin_stop_id or "").isdigit() else None
        if origin is None:
            errors["origin"] = "Choose a starting stop."
        dest = self._resolve_destination(destination)
        if dest is None:
            errors["destination"] = "Choose a destination."
        elif origin and all(s.id == origin.id for s in dest[1]):
            errors["destination"] = "Origin and destination must be different."
        if errors:
            raise ValidationError("Please choose a different origin and destination.", fields=errors)
        label, dest_stops = dest
        dest_ids = [s.id for s in dest_stops if s.id != origin.id]

        # Step 5 – Compute Shortest Path (Dijkstra)
        today = self.timetable.today()
        finder, routes, schedules = self._finder_for_today(today)
        plan = finder.find_path(origin.id, dest_ids)
        base = {"origin": origin, "destination_label": label, "note": ESTIMATE_NOTE}
        if plan is None:                                                                               # 6a
            self.audit.usage(user, "ROUTE_SEARCH", origin_stop_id=origin.id, destination_label=label, path_found=False)
            return {**base, "found": False,
                    "message": f"No shuttle connection is available between {origin.name} and {label} right now.",
                    "alerts": self.related_alerts([origin.id, *dest_ids])}

        # Steps 6–7 – legs with next departures, transfer waits and active delays
        delays = self.arrivals.delays_by_route()
        clock_min, timed, legs, transfers = today.minutes, True, [], []
        for i, leg in enumerate(plan.legs):
            route = routes[leg.route_id]
            delay = delays.get(leg.route_id, 0)
            out = {"route_id": leg.route_id, "route_code": leg.route_code, "route_name": leg.route_name, "color": leg.color,
                   "from_stop": leg.from_stop_name, "to_stop": leg.to_stop_name, "from_stop_id": leg.from_stop_id,
                   "ride_minutes": leg.ride_minutes, "stops": len(leg.stop_ids) - 1, "delay": delay,
                   "departure": None, "arrival": None, "wait": None, "no_more_today": False}
            if timed:
                times = [m + delay for m in self.timetable.times_at_stop(route, schedules[route.id], leg.from_stop_id)]
                board = next((m for m in times if m >= clock_min), None)
                if board is None:                                                                      # 7a
                    timed = False
                    out["no_more_today"] = True
                else:
                    out["wait"] = board - clock_min
                    out["dep_min"], out["departure"] = board, fmt12(board)
                    clock_min = board + leg.ride_minutes
                    out["arr_min"], out["arrival"] = clock_min, fmt12(clock_min)
            if i > 0:
                transfers.append({"at_stop": leg.from_stop_name, "from_route": legs[-1]["route_code"], "to_route": leg.route_code,
                                  "wait": out["wait"] if timed else None})
                out["transfer_wait"] = out["wait"] if timed else None
            legs.append(out)

        next_service = None
        blocked = next((l for l in legs if l["no_more_today"]), None)
        if blocked:
            nxt = self.timetable.first_time_on_following_days(routes[blocked["route_id"]], blocked["from_stop_id"], today.date)
            if nxt:
                next_service = f"{WEEKDAYS[nxt['dow']]} at {nxt['label']} (Route {blocked['route_code']})"
        result = {**base, "found": True, "legs": legs, "transfers": transfers, "transfer_count": plan.transfers,
                  "graph_cost": plan.cost, "timed": timed,
                  "total_minutes": (legs[-1]["arr_min"] - legs[0]["dep_min"]) if timed else plan.cost,
                  "depart_at": legs[0]["departure"] if timed else None, "arrive_at": legs[-1]["arrival"] if timed else None,
                  "message": None if timed else "No more departures today" + (f" – next service {next_service}" if next_service else "") + "."}
        self.audit.usage(user, "ROUTE_SEARCH", origin_stop_id=origin.id, destination_label=label, path_found=True)  # step 9
        return result

    def related_alerts(self, stop_ids):
        """Active alerts on any route serving the given stops, plus general announcements."""
        route_ids = {r.id for r in self.route_repo.find_all() if any(r.serves_stop(s) for s in stop_ids)}
        return [a for a in self.alerts.list_active() if a.route_id is None or a.route_id in route_ids]
