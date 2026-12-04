"""TimetableService – the single place where stop times are calculated.

    time at stop = trip departure + cumulative travel minutes to the stop   (FR-3.3)

Route views, timetables, arrival estimates and the Route Finder all use it,
so every screen shows the same numbers (NFR-QA-5).
"""
from ..timeutil import add_days, campus_day, dow_of, fmt12, to_hhmm, to_minutes


class TimetableService:
    def __init__(self, schedule_repo, clock):
        self.schedule_repo = schedule_repo
        self.clock = clock

    def today(self):
        return campus_day(self.clock.now())

    def published_by_route(self, date_str, dow=None):
        """route_id → the published Schedule in effect on the date."""
        dow = dow_of(date_str) if dow is None else dow
        return {s.route_id: s for s in self.schedule_repo.find_published_for_date(date_str, dow)}

    @staticmethod
    def times_at_stop(route, schedule, stop_id):
        offset = route.cumulative_minutes().get(stop_id)
        if offset is None or schedule is None:
            return []
        return [d + offset for d in schedule.departure_minutes()]

    def first_time_on_following_days(self, route, stop_id, from_date):
        """First scheduled time at the stop on the next day with service (within a week)."""
        for i in range(1, 8):
            d = add_days(from_date, i)
            times = self.times_at_stop(route, self.published_by_route(d).get(route.id), stop_id)
            if times:
                return {"date": d, "dow": dow_of(d), "minutes": times[0], "label": fmt12(times[0]),
                        "is_tomorrow": i == 1}
        return None

    @staticmethod
    def grid(route, schedule, past_before=None):
        """Stops × trips timetable for one schedule (UC-05); past cells flagged for today."""
        cum = route.cumulative_minutes()
        deps = schedule.departure_minutes()
        rows = []
        for s in route.stops:
            cells = []
            for d in deps:
                m = d + cum[s.stop_id]
                cells.append({"minutes": m, "label": fmt12(m), "past": past_before is not None and m < past_before})
            rows.append({"stop_id": s.stop_id, "stop_name": s.stop_name, "cumulative": cum[s.stop_id], "times": cells})
        return {"trips": [fmt12(d) for d in deps], "rows": rows}

    @staticmethod
    def generate_trips(first, last, frequency):
        """Trip times from first/last departure and a frequency in minutes (FR-8.2)."""
        return [to_hhmm(m) for m in range(to_minutes(first), to_minutes(last) + 1, frequency)]
