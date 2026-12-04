"""StatisticsService – aggregate usage statistics (UC-15; FR-12.1 – FR-12.4).
Only aggregates are shown – never individual users' activity (NFR-SE-6)."""
import csv
import io
from datetime import timedelta

from ..timeutil import add_days, campus_day, campus_to_instant, fmt_date
from ..validation import Validator


class StatisticsService:
    def __init__(self, usage_repo, user_repo, clock, active_window_minutes=15):
        self.usage_repo = usage_repo
        self.user_repo = user_repo
        self.clock = clock
        self.active_window = active_window_minutes

    def period(self, period="7d", start=None, end=None):
        """'7d' (default), '30d' or 'custom' with inclusive campus dates."""
        today = campus_day(self.clock.now()).date
        if period == "custom":
            v = Validator({"start": start, "end": end}).date("start", "Start date", required=True).date("end", "End date", required=True)
            if v.ok and end < start:
                v.fail("end", "End date must not be before the start date.")                            # 4a
            v.raise_if_invalid()
            first, last, label = start, end, f"{fmt_date(start)} – {fmt_date(end)}"
        else:
            days = 30 if period == "30d" else 7
            first, last, label = add_days(today, -(days - 1)), today, f"Last {days} days"
        return {"key": period if period in ("30d", "custom") else "7d", "label": label, "start": first, "end": last,
                "from": campus_to_instant(first, 0), "to": campus_to_instant(add_days(last, 1), 0)}

    def summary(self, period="7d", start=None, end=None):
        p = self.period(period, start, end)
        events = self.usage_repo.count_events(p["from"], p["to"])
        return {
            "period": p,
            "has_data": events > 0,
            "message": None if events else "No usage data for the selected period.",                     # 2a
            "top_routes": self.usage_repo.top_routes(p["from"], p["to"], 5),
            "searches": self.usage_repo.count_by_type("ROUTE_SEARCH", p["from"], p["to"]),
            "top_destinations": self.usage_repo.top_destinations(p["from"], p["to"], 5),
            "registered_students": self.user_repo.count_students(),
            "active_users": self.usage_repo.count_active_users(self.clock.now() - timedelta(minutes=self.active_window)),
        }

    def csv(self, period="7d", start=None, end=None):
        """FR-12.4: CSV export of the aggregates."""
        s = self.summary(period, start, end)
        out = io.StringIO()
        w = csv.writer(out)
        w.writerows([["Metric", "Value"], ["Period", s["period"]["label"]], ["Route Finder searches", s["searches"]],
                     ["Registered students", s["registered_students"]], ["Active users (last 15 min)", s["active_users"]], []])
        w.writerow(["Rank", "Route", "Views"])
        w.writerows([[i, f"{r['code']} – {r['name']}", r["views"]] for i, r in enumerate(s["top_routes"], 1)])
        w.writerow([])
        w.writerow(["Rank", "Destination", "Searches"])
        w.writerows([[i, d["destination"], d["searches"]] for i, d in enumerate(s["top_destinations"], 1)])
        return out.getvalue()
