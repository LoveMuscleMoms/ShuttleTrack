"""Acceptance tests UC-03 – UC-08 (student functions).
Clock: Wednesday 21 October 2026, 2:00 PM campus time."""
import unittest

from tests.helpers import AppTestCase, Browser, at


class StudentViewsTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.s = self.student()

    def api(self, path):
        r = self.s.get(path)
        self.assertEqual(r.status_code, 200, path)
        return r.get_json()

    def route_summary(self, code):
        return next(r for r in self.api("/api/routes")["routes"] if r["code"] == code)

    # UC-03 -----------------------------------------------------------------
    def test_tc_03_1_routes_with_next_departure(self):
        routes = self.api("/api/routes")["routes"]
        self.assertEqual([r["code"] for r in routes], ["A", "B", "C", "D"])
        self.assertEqual(self.route_summary("A")["next_departure"], "2:00 PM")
        self.assertEqual(self.route_summary("C")["next_departure"], "2:15 PM")
        page = Browser.text(self.s.get("/"))
        self.assertIn("Campus Loop", page)
        self.assertIn("Next departure 2:00 PM", page)
        self.assertIn('class="badge ok">Active', page, "status has a text label (UI-5)")

    # UC-04 -----------------------------------------------------------------
    def test_tc_04_1_route_a_stops_in_order(self):
        d = self.api(f"/api/routes/{self.route_id('A')}")
        self.assertEqual([(s["stop_name"], s["minutes_from_prev"], s["cumulative"]) for s in d["stops"][:3]],
                         [("Student Center", 0, 0), ("Library", 4, 4), ("Main Gate", 4, 8)])
        self.assertEqual(d["stops"][2]["next_scheduled"], "2:08 PM")
        self.assertTrue(d["is_loop"])
        self.assertIn("+4 min from previous", Browser.text(self.s.get(f"/routes/{self.route_id('A')}")))

    def test_fr_2_4_routes_serving_a_stop(self):
        page = Browser.text(self.s.get("/stops"))
        self.assertIn("Main Gate</span><span class=\"sub\">Routes A, C, D", page)

    # UC-05 -----------------------------------------------------------------
    def test_tc_05_1_timetable_matches_published_trips(self):
        d = self.api(f"/api/routes/{self.route_id('A')}/schedule")
        self.assertEqual(len(d["timetable"]["trips"]), 31)
        main_gate = next(r for r in d["timetable"]["rows"] if r["stop_name"] == "Main Gate")
        self.assertEqual(main_gate["times"][0]["label"], "7:08 AM")
        self.assertTrue(main_gate["times"][0]["past"], "past trips today are greyed out")
        self.assertFalse(main_gate["times"][30]["past"])
        page = Browser.text(self.s.get(f"/schedules?route={self.route_id('A')}"))
        self.assertIn('<td class="past">7:08 AM</td>', page)

    def test_tc_05_2_no_service_day(self):
        self.assertIn("No service on Sunday", Browser.text(self.s.get(f"/schedules?route={self.route_id('A')}&day=0")))

    # UC-06 -----------------------------------------------------------------
    def arrivals(self, stop="Main Gate", code="A", browser=None):
        r = (browser or self.s).get(f"/api/stops/{self.stop_id(stop)}/arrivals").get_json()
        return next(x for x in r["routes"] if x["route"]["code"] == code), r

    def test_tc_06_1_on_schedule_eta(self):
        a, body = self.arrivals()
        self.assertEqual(a["label"], "On schedule")
        self.assertEqual([t["estimated"] for t in a["arrivals"]], ["2:08 PM", "2:38 PM", "3:08 PM"])
        self.assertIn("estimates based on the schedule", body["note"])
        page = Browser.text(self.s.get(f"/stops/{self.stop_id('Main Gate')}"))
        self.assertIn('data-refresh="60"', page, "FR-4.5 auto-refresh")
        self.assertIn("2:08 PM", Browser.text(self.s.get(f"/stops/{self.stop_id('Main Gate')}?partial=1")))

    def test_tc_06_3_after_last_trip_shows_tomorrow(self):
        self.clock.set(at("23:30"))
        s = self.student()
        a, _ = self.arrivals(browser=s)
        self.assertEqual(a["status"], "NO_MORE_TODAY")
        self.assertEqual(a["next_service"]["label"], "7:08 AM")
        routes = s.get("/api/routes").get_json()["routes"]
        self.assertEqual(next(r for r in routes if r["code"] == "A")["next_label"], "Service ended – first trip tomorrow at 7:00 AM")
        f = s.post_json("/api/finder/search", {"origin": self.stop_id("Student Center"), "destination": f"stop:{self.stop_id('Main Gate')}"}).get_json()
        self.assertFalse(f["timed"])
        self.assertIn("No more departures today – next service Thursday at 7:00 AM (Route A)", f["message"])

    def test_uc06_r2_no_service_today(self):
        self.clock.set(at("12:00", "2026-10-25"))  # Sunday
        s = self.student()
        a, body = self.arrivals(browser=s)
        self.assertEqual(a["label"], "No service today")
        self.assertEqual(next(x for x in body["routes"] if x["route"]["code"] == "D")["status"], "ON_SCHEDULE")

    # UC-07 -----------------------------------------------------------------
    def find(self, origin, destination, browser=None):
        return (browser or self.s).post_json("/api/finder/search", {"origin": self.stop_id(origin), "destination": destination})

    def test_tc_07_1_a_then_c_with_transfer(self):
        r = self.find("Student Center", "landmark:Walmart").get_json()
        self.assertTrue(r["found"])
        self.assertEqual([(l["route_code"], l["from_stop"], l["to_stop"]) for l in r["legs"]],
                         [("A", "Student Center", "Main Gate"), ("C", "Main Gate", "Walmart Supercenter")])
        self.assertEqual(r["graph_cost"], 31)
        self.assertEqual(r["transfers"][0]["at_stop"], "Main Gate")
        # A leaves 2:00, reaches Main Gate 2:08; C leaves Main Gate 2:15 → wait 7, arrive 2:33.
        self.assertEqual((r["legs"][0]["departure"], r["transfers"][0]["wait"], r["arrive_at"], r["total_minutes"]),
                         ("2:00 PM", 7, "2:33 PM", 33))
        page = Browser.text(self.s.post("/finder", {"origin": self.stop_id("Student Center"), "destination": "landmark:Walmart"}))
        self.assertIn("Transfer at <strong>Main Gate</strong> to Route C, wait ≈ 7 min", page)

    def test_uc07_4a_validation(self):
        r = self.s.post("/finder", {"origin": "", "destination": f"stop:{self.stop_id('Main Gate')}"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Choose a starting stop.", Browser.text(r))
        same = self.find("Main Gate", f"stop:{self.stop_id('Main Gate')}")
        self.assertEqual(same.status_code, 400)
        self.assertEqual(same.get_json()["error"]["fields"]["destination"], "Origin and destination must be different.")

    # UC-08 -----------------------------------------------------------------
    def test_tc_08_3_no_alerts(self):
        self.assertIn("All shuttles are running as scheduled.", Browser.text(self.s.get("/alerts")))
        self.assertNotIn("alert-banner", Browser.text(self.s.get("/partials/banner")))

    def test_help_page_is_public(self):
        self.assertEqual(self.browser().get("/help").status_code, 200)


class DelaysAndClosuresTest(AppTestCase):
    """UC-13 / UC-14 effects seen by students – runs in order on one database."""

    def test_flow(self):
        admin, s = self.admin(), self.student()
        A, C, D = self.route_id("A"), self.route_id("C"), self.route_id("D")
        mg = self.stop_id("Main Gate")

        # TC-13-1 / TC-06-2 / TC-03-2 – a 15-minute delay on Route A
        r = admin.post("/admin/alerts", {"form": "delay", "route_id": A, "delay_minutes": 15, "message": "Traffic on Prospect Rd"})
        self.assertEqual(r.status_code, 302)
        a = next(x for x in s.get(f"/api/stops/{mg}/arrivals").get_json()["routes"] if x["route"]["code"] == "A")
        self.assertEqual(a["label"], "Delayed +15 min")
        self.assertEqual((a["arrivals"][0]["scheduled"], a["arrivals"][0]["estimated"]), ("2:08 PM", "2:23 PM"))
        self.assertIn("Delayed +15 min", Browser.text(s.get("/")))
        self.assertIn("Route A delayed ~15 min", Browser.text(s.get("/partials/banner")), "TC-08-1 banner")

        # UC-13 3a – a second delay on the same route offers to update the existing one
        r = admin.post("/admin/alerts", {"form": "delay", "route_id": A, "delay_minutes": 20, "message": "Worse traffic"})
        self.assertIn("already has an active delay", Browser.text(r))
        admin.post("/admin/alerts", {"form": "delay", "route_id": A, "delay_minutes": 20, "message": "Worse traffic", "replace_existing": "1"})
        delays = [x for x in s.get("/api/alerts").get_json()["alerts"] if x["type"] == "DELAY"]
        self.assertEqual([(x["delayMinutes"], x["message"]) for x in delays], [(20, "Worse traffic")])

        # TC-13-3 – end early
        admin.post(f"/admin/alerts/{delays[0]['id']}/end")
        a = next(x for x in s.get(f"/api/stops/{mg}/arrivals").get_json()["routes"] if x["route"]["code"] == "A")
        self.assertEqual(a["label"], "On schedule")

        # TC-14-1 / TC-07-2 – disable Route C
        r = admin.post(f"/admin/routes/{C}/disable", {"reason": "Flooding on Hwy 711"})
        self.assertEqual(r.status_code, 302)
        routes = s.get("/api/routes").get_json()["routes"]
        self.assertEqual(routes[-1]["code"], "C", "TC-03-3 disabled route listed last")
        self.assertEqual((routes[-1]["status_label"], routes[-1]["reason"]), ("Not in service", "Flooding on Hwy 711"))
        f = s.post_json("/api/finder/search", {"origin": self.stop_id("Student Center"), "destination": "landmark:Walmart"}).get_json()
        self.assertEqual(([l["route_code"] for l in f["legs"]], f["graph_cost"]), (["A", "B"], 36))
        self.assertTrue(any(x["type"] == "DISRUPTION" for x in s.get("/api/alerts").get_json()["alerts"]))

        # TC-04-2 – disabled route: reason, no times
        page = Browser.text(s.get(f"/routes/{C}"))
        self.assertIn("Not in service</strong> – Flooding on Hwy 711", page)
        self.assertNotIn(" · next ", page)

        # TC-14-2 – no reason
        r = admin.post(f"/admin/routes/{D}/disable", {"reason": "  "})
        self.assertEqual(r.status_code, 400)
        self.assertIn("A reason is required.", Browser.text(r))

        # TC-07-3 – destination served only by a disabled route
        admin.post(f"/admin/routes/{D}/disable", {"reason": "Vehicle breakdown"})
        f = s.post_json("/api/finder/search", {"origin": self.stop_id("Student Center"), "destination": "landmark:Airport"}).get_json()
        self.assertFalse(f["found"])
        self.assertIn("No shuttle connection is available between Student Center and Airport", f["message"])
        self.assertTrue(any(x["type"] == "DISRUPTION" and x["routeCode"] == "D" for x in f["alerts"]))

        # TC-14-3 – re-enable
        admin.post(f"/admin/routes/{C}/enable")
        admin.post(f"/admin/routes/{D}/enable")
        self.assertEqual(s.get("/api/alerts").get_json()["alerts"], [])
        f = s.post_json("/api/finder/search", {"origin": self.stop_id("Student Center"), "destination": "landmark:Walmart"}).get_json()
        self.assertEqual([l["route_code"] for l in f["legs"]], ["A", "C"])

        # TC-08-2 – an announcement disappears at its expiry time
        admin.post("/admin/alerts", {"form": "announcement", "message": "Holiday hours Friday", "expires_at": "2026-10-21T14:30"})
        self.assertEqual(len(s.get("/api/alerts").get_json()["alerts"]), 1)
        self.clock.advance(31)
        s2 = self.student()
        self.assertEqual(s2.get("/api/alerts").get_json()["alerts"], [])


if __name__ == "__main__":
    unittest.main()
