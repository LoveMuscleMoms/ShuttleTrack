"""Acceptance tests UC-09 – UC-15 (administrator functions).
Clock: Wednesday 21 October 2026, 2:00 PM campus time."""
import unittest

from tests.helpers import AppTestCase, Browser


class StopsTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.a = self.admin()

    def test_tc_10_1_landmark_becomes_destination(self):
        r = self.a.post("/admin/stops/new", {"name": "Stadium Gate", "latitude": "34.694", "longitude": "-79.205",
                                             "landmark_tags": "Tailgate Lot, Stadium East"})
        self.assertEqual(r.status_code, 302)
        page = Browser.text(self.student().get("/finder"))
        self.assertIn('value="landmark:Tailgate Lot"', page)

    def test_uc10_4a_duplicate_name(self):
        r = self.a.post("/admin/stops/new", {"name": "library"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("A stop with this name already exists.", Browser.text(r))

    def test_tc_10_2_stop_in_use_cannot_be_deleted(self):
        mg = self.stop_id("Main Gate")
        page = Browser.text(self.a.get(f"/admin/stops/{mg}/delete"))
        self.assertIn("cannot be deleted", page)
        for code in ("Route A", "Route C", "Route D"):
            self.assertIn(code, page)
        self.a.post(f"/admin/stops/{mg}/delete")
        self.assertIsNotNone(self.db.one("SELECT 1 FROM stop WHERE stop_id = ?", (mg,)))

    def test_tc_10_3_invalid_latitude(self):
        r = self.a.post("/admin/stops/new", {"name": "North Pole", "latitude": "95", "longitude": "10"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Latitude must be between -90 and 90.", Browser.text(r))

    def test_uc10_2c_unused_stop_deleted(self):
        self.a.post("/admin/stops/new", {"name": "Temporary Stop"})
        sid = self.db.scalar("SELECT stop_id FROM stop WHERE name = 'Temporary Stop'")
        self.assertEqual(self.a.post(f"/admin/stops/{sid}/delete").status_code, 302)
        self.assertIsNone(self.db.one("SELECT 1 FROM stop WHERE stop_id = ?", (sid,)))

    def test_nfr_se_4_sql_injection_is_data(self):
        self.a.post("/admin/stops/new", {"name": "x'); DROP TABLE route; --"})
        self.assertGreaterEqual(self.db.scalar("SELECT count(*) FROM route"), 4)


class RoutesAndSchedulesTest(AppTestCase):
    """UC-09 and UC-11 – one ordered flow on a shared database."""

    def route_post(self, path, code, name, stops, **extra):
        data = {"code": code, "name": name, "color": "#DC2626", "description": "", **extra}
        from werkzeug.datastructures import MultiDict
        body = MultiDict(list(data.items()))
        for sid, minutes in stops:
            body.add("stop_id", sid)
            body.add("minutes", minutes)
        body.add("csrf_token", self.a.csrf())
        return self.a.client.post(path, data=body)

    def test_flow(self):
        self.a = self.admin()
        s = self.student()
        sc, ath = self.stop_id("Student Center"), self.stop_id("Athletics Complex")
        self.a.post("/admin/stops/new", {"name": "Stadium Gate"})
        gate = self.db.scalar("SELECT stop_id FROM stop WHERE name = 'Stadium Gate'")

        # TC-09-1 add route E with 3 stops
        r = self.route_post("/admin/routes/new", "e", "Stadium", [(sc, ""), (ath, 6), (gate, 3)])
        self.assertEqual(r.status_code, 302)
        e = self.db.scalar("SELECT route_id FROM route WHERE code = 'E'")
        self.assertEqual([x["stop_name"] for x in s.get(f"/api/routes/{e}").get_json()["stops"]],
                         ["Student Center", "Athletics Complex", "Stadium Gate"])
        self.assertIn("No service today", Browser.text(s.get("/")))

        # TC-09-2 duplicate code
        r = self.route_post("/admin/routes/new", "A", "Copy", [(sc, ""), (ath, 3)])
        self.assertEqual(r.status_code, 400)
        self.assertIn("Route code already exists.", Browser.text(r))

        # UC-09 6b fewer than two stops / invalid minutes
        self.assertIn("A route needs at least two stops.", Browser.text(self.route_post("/admin/routes/new", "Z", "Tiny", [(sc, "")])))
        self.assertIn("travel minutes must be 1–120", Browser.text(self.route_post("/admin/routes/new", "Z", "Bad", [(sc, ""), (ath, 0)])))

        # TC-09-3 insert Downtown Pembroke into Route C; Route Finder uses it
        C = self.route_id("C")
        r = self.route_post(f"/admin/routes/{C}/edit", "C", "Food Lion",
                            [(self.stop_id("Main Gate"), ""), (self.stop_id("Downtown Pembroke"), 2), (self.stop_id("Pembroke Town Hall"), 5),
                             (self.stop_id("Food Lion"), 7), (self.stop_id("Walmart Supercenter"), 5)])
        self.assertEqual(r.status_code, 302)
        self.assertEqual([x["stop_name"] for x in s.get(f"/api/routes/{C}").get_json()["stops"]],
                         ["Main Gate", "Downtown Pembroke", "Pembroke Town Hall", "Food Lion", "Walmart Supercenter"])
        f = s.post_json("/api/finder/search", {"origin": self.stop_id("Main Gate"), "destination": f"stop:{self.stop_id('Downtown Pembroke')}"}).get_json()
        self.assertEqual([(l["route_code"], l["ride_minutes"]) for l in f["legs"]], [("C", 2)])

        # TC-11-1 generate 07:00–22:00 every 30 min → 31 trips (preview, then draft)
        sched = {"route_id": e, "days_of_week": ["1", "2", "3", "4", "5"], "effective_from": "2026-08-17", "effective_to": "2026-12-11",
                 "mode": "generate", "first": "07:00", "last": "22:00", "frequency": "30"}
        preview = Browser.text(self.a.post("/admin/schedules/new", {**sched, "action": "preview"}))
        self.assertIn("Preview · 31 trips on Route E", preview)
        self.assertIn("7:09 AM", preview, "times at every stop")
        r = self.a.client.post("/admin/schedules/new", data={**sched, "action": "save", "csrf_token": self.a.csrf()})
        self.assertEqual(r.status_code, 302)
        draft = self.db.scalar("SELECT max(schedule_id) FROM schedule")
        self.assertEqual(self.db.scalar("SELECT count(*) FROM trip WHERE schedule_id = ?", (draft,)), 31)

        # TC-11-2 / TC-05-3 a draft is not visible to students
        self.assertIsNone(s.get(f"/api/routes/{e}/schedule").get_json()["timetable"])

        # publish → visible
        self.a.post(f"/admin/schedules/{draft}/publish")
        self.assertEqual(len(s.get(f"/api/routes/{e}/schedule").get_json()["timetable"]["trips"]), 31)

        # TC-11-3 an overlapping schedule is refused and the conflict named
        self.a.client.post("/admin/schedules/new", data={"route_id": e, "days_of_week": ["3"], "effective_from": "2026-10-01",
                                                         "effective_to": "2026-10-31", "mode": "list", "trips": "09:00",
                                                         "action": "save", "csrf_token": self.a.csrf()})
        second = self.db.scalar("SELECT max(schedule_id) FROM schedule")
        r = self.a.post(f"/admin/schedules/{second}/publish", follow_redirects=True)
        self.assertIn(f"overlaps published schedule #{draft}", Browser.text(r))
        self.assertEqual(self.db.scalar("SELECT status FROM schedule WHERE schedule_id = ?", (second,)), "DRAFT")

        # UC-11 3a invalid generator input
        r = self.a.post("/admin/schedules/new", {**sched, "first": "10:00", "last": "09:00", "frequency": "2", "action": "save"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("must be between 5 and 240", Browser.text(r))
        self.assertIn("Last departure must not be earlier than the first.", Browser.text(r))

        # FR-8.5 editing a published schedule saves a new draft
        r = self.a.client.post(f"/admin/schedules/{draft}/edit", data={"days_of_week": ["1", "2", "3", "4", "5"], "effective_from": "2026-08-17",
                                                                       "effective_to": "2026-12-11", "mode": "list", "trips": "08:00 12:00 16:00",
                                                                       "action": "save", "csrf_token": self.a.csrf()})
        replacement = self.db.scalar("SELECT max(schedule_id) FROM schedule")
        self.assertEqual(self.db.scalar("SELECT replaces_schedule_id FROM schedule WHERE schedule_id = ?", (replacement,)), draft)
        self.assertEqual(len(s.get(f"/api/routes/{e}/schedule").get_json()["timetable"]["trips"]), 31, "old version still visible")
        self.a.post(f"/admin/schedules/{replacement}/publish")
        self.assertEqual(len(s.get(f"/api/routes/{e}/schedule").get_json()["timetable"]["trips"]), 3)
        self.assertEqual(self.db.scalar("SELECT status FROM schedule WHERE schedule_id = ?", (draft,)), "ARCHIVED")

        # UC-11 8a publishing for a disabled route warns
        self.a.post(f"/admin/routes/{e}/disable", {"reason": "No game this week"})
        self.a.client.post("/admin/schedules/new", data={"route_id": e, "days_of_week": ["6"], "effective_from": "2026-10-01",
                                                         "effective_to": "2026-10-31", "mode": "list", "trips": "12:00",
                                                         "action": "save", "csrf_token": self.a.csrf()})
        sat = self.db.scalar("SELECT max(schedule_id) FROM schedule")
        r = self.a.post(f"/admin/schedules/{sat}/publish", follow_redirects=True)
        self.assertIn("will not be used until the route is re-enabled", Browser.text(r))
        self.a.post(f"/admin/routes/{e}/enable")

        # FR-7.3 delete needs confirmation listing dependants, then cascades
        page = Browser.text(self.a.get(f"/admin/routes/{e}/delete"))
        self.assertIn("4 schedule(s)", page)
        r = self.a.post(f"/admin/routes/{e}/delete", {"confirm": "no"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.a.post(f"/admin/routes/{e}/delete", {"confirm": "yes"}).status_code, 302)
        self.assertEqual(self.db.scalar("SELECT count(*) FROM schedule WHERE route_id = ?", (e,)), 0)

        # NFR-SE-7 every change is in the audit log
        actions = {f"{x['action']} {x['entity_type']}" for x in self.db.query("SELECT action, entity_type FROM audit_log")}
        for expected in ("CREATE STOP", "CREATE ROUTE", "UPDATE ROUTE", "CREATE SCHEDULE", "PUBLISH SCHEDULE", "DISABLE ROUTE",
                         "ENABLE ROUTE", "DELETE ROUTE"):
            self.assertIn(expected, actions)
        self.assertIn("PUBLISH", Browser.text(self.a.get("/admin/audit")))


class FleetTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.a = self.admin()

    def assign(self, **kw):
        data = {"route_id": self.route_id("A"), "shuttle_id": 1, "driver_id": 1, "service_date": "2026-10-22",
                "start_time": "07:00", "end_time": "15:00", **kw}
        return self.a.post("/admin/fleet/assignment", data)

    def test_tc_12_flow(self):
        # TC-12-1
        r = self.assign()
        self.assertEqual(r.status_code, 302)
        self.assertIn("Assignment saved: S-01 / J. Smith on Route A", Browser.text(self.a.get(r.headers["Location"])))
        # TC-12-2 driver double-booked
        r = self.assign(route_id=self.route_id("B"), shuttle_id=3, start_time="14:00", end_time="20:00")
        self.assertEqual(r.status_code, 409)
        self.assertIn("Driver J. Smith is already assigned to Route A from 07:00 to 15:00", Browser.text(r))
        # adjacent windows do not conflict
        self.assertEqual(self.assign(route_id=self.route_id("B"), shuttle_id=3, start_time="15:00", end_time="20:00").status_code, 302)
        # TC-12-3 out-of-service shuttle
        self.a.post("/admin/fleet/shuttle", {"id": 3, "vehicle_no": "S-03", "capacity": 16})  # no in_service → out of service
        r = self.assign(route_id=self.route_id("C"), shuttle_id=3, driver_id=2, service_date="2026-10-23", start_time="08:00", end_time="10:00")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Shuttle is out of service.", Browser.text(r))
        self.assertNotIn(">S-03 (16 seats)<", Browser.text(self.a.get("/admin/fleet")), "not offered for new assignments")
        # UC-12 3a end before start; FR-9.5 list for a day
        r = self.assign(shuttle_id=2, driver_id=2, service_date="2026-10-23", start_time="10:00", end_time="09:00")
        self.assertIn("End time must be after the start time.", Browser.text(r))
        self.assertEqual(len(self.c.fleet.list_assignments("2026-10-22")), 2)

    def test_driver_and_shuttle_records(self):
        self.assertEqual(self.a.post("/admin/fleet/driver", {"full_name": "T. Oxendine", "phone": "910-555-0199", "is_active": "1"}).status_code, 302)
        self.assertIn("Enter a valid phone number.", Browser.text(self.a.post("/admin/fleet/driver", {"full_name": "Bad", "phone": "call me"})))
        self.assertIn("Vehicle number already exists.", Browser.text(self.a.post("/admin/fleet/shuttle", {"vehicle_no": "s-01", "capacity": 20, "in_service": "1"})))


class AlertValidationTest(AppTestCase):
    def test_tc_13_2_delay_bounds(self):
        a = self.admin()
        for minutes in (0, 200):
            r = a.post("/admin/alerts", {"form": "delay", "route_id": self.route_id("B"), "delay_minutes": minutes, "message": "Test"})
            self.assertEqual(r.status_code, 400)
            self.assertIn("Delay minutes must be between 1 and 180.", Browser.text(r))

    def test_expiry_must_be_future_and_disruptions_cannot_be_ended_directly(self):
        a = self.admin()
        r = a.post("/admin/alerts", {"form": "announcement", "message": "Old news", "expires_at": "2026-10-21T13:00"})
        self.assertIn("Expiry time must be in the future.", Browser.text(r))
        a.post(f"/admin/routes/{self.route_id('D')}/disable", {"reason": "Storm"})
        alert_id = self.db.scalar("SELECT alert_id FROM service_alert WHERE type = 'DISRUPTION'")
        r = a.post(f"/admin/alerts/{alert_id}/end", follow_redirects=True)
        self.assertIn("Re-enable the route to end a disruption alert.", Browser.text(r))


class StatisticsTest(AppTestCase):
    def test_tc_15_1_and_15_2_ranking_and_active_users(self):
        s = self.student()
        for _ in range(5):
            s.get(f"/routes/{self.route_id('A')}")
        for _ in range(3):
            s.get(f"/routes/{self.route_id('B')}")
        other = self.browser()
        other.get("/register")
        other.post("/register", {"full_name": "Second Student", "email": "second@uncp.edu", "password": "Shuttle2026", "confirm_password": "Shuttle2026"})
        other.login("second@uncp.edu", "Shuttle2026")
        other.get(f"/routes/{self.route_id('B')}")
        s.post("/finder", {"origin": self.stop_id("Student Center"), "destination": "landmark:Walmart"})
        a = self.admin()
        st = self.c.statistics.summary("7d")
        self.assertEqual([(r["code"], r["views"]) for r in st["top_routes"][:2]], [("A", 5), ("B", 4)])
        self.assertEqual(st["active_users"], 3, "student, second student and admin were active in the last 15 minutes")
        self.assertEqual(st["registered_students"], 2)
        self.assertEqual((st["searches"], st["top_destinations"][0]["destination"]), (1, "Walmart"))
        page = Browser.text(a.get("/admin/statistics"))
        self.assertIn("Most-viewed routes", page)
        self.assertIn("A – Campus Loop", page)

    def test_tc_15_3_no_data_and_csv(self):
        a = self.admin()
        page = Browser.text(a.get("/admin/statistics?period=custom&start=2025-01-01&end=2025-01-31"))
        self.assertIn("No usage data for the selected period.", page)
        r = a.get("/admin/statistics?period=custom&start=2026-02-01&end=2026-01-01")
        self.assertEqual(r.status_code, 400)
        self.assertIn("End date must not be before the start date.", Browser.text(r))
        csv = a.get("/admin/statistics.csv")
        self.assertEqual(csv.mimetype, "text/csv")
        self.assertIn("Route Finder searches", csv.get_data(as_text=True))

    def test_dashboard(self):
        page = Browser.text(self.admin().get("/admin/"))
        self.assertIn("Active routes", page)
        self.assertIn("S-01 / J. Smith", page)


if __name__ == "__main__":
    unittest.main()
