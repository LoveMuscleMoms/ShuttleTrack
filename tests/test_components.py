"""Component (integration) tests for Assignment #4.

Each test drives a business-layer service directly through the Container, so the
service, its repositories, the SQLite database and the fixed test clock are
exercised together, without the web layer. IDs: CT-nn.
"""
import unittest

from shuttletrack.errors import (AccountLockedError, AuthenticationError, ConflictError, NotFoundError,
                                 ValidationError)
from shuttletrack.timeutil import fmt12
from tests.helpers import AppTestCase, TEST_DATE, at


class ComponentCase(AppTestCase):
    @property
    def admin_user(self):
        return self.c.user_repo.find_by_email("admin@uncp.edu")

    def arrivals_row(self, code="A", stop="Main Gate"):
        data = self.c.arrivals.arrivals_at_stop(self.stop_id(stop))
        return next(r for r in data["routes"] if r["route"]["code"] == code)


class AuthServiceComponentTest(ComponentCase):
    def test_ct_01_register_creates_hashed_student_and_rejects_bad_input(self):
        user = self.c.auth.register({"full_name": "Grace Hopper", "email": "grace@uncp.edu",
                                     "password": "Cobol1959", "confirm_password": "Cobol1959"})
        self.assertEqual(user.role, "STUDENT")
        stored = self.db.scalar("SELECT password_hash FROM app_user WHERE email = 'grace@uncp.edu'")
        self.assertTrue(stored.startswith("scrypt$"))
        with self.assertRaises(ConflictError):
            self.c.auth.register({"full_name": "Grace Again", "email": "GRACE@uncp.edu",
                                  "password": "Cobol1959", "confirm_password": "Cobol1959"})
        with self.assertRaises(ValidationError) as ctx:
            self.c.auth.register({"full_name": "X", "email": "x@gmail.com", "password": "short", "confirm_password": "other"})
        self.assertEqual(set(ctx.exception.fields), {"full_name", "email", "password"})

    def test_ct_02_lockout_after_five_failures_and_unlock_after_fifteen_minutes(self):
        self.c.auth.register({"full_name": "Lock Me", "email": "lockme@uncp.edu",
                              "password": "Shuttle2026", "confirm_password": "Shuttle2026"})
        for _ in range(4):
            with self.assertRaises(AuthenticationError):
                self.c.auth.login("lockme@uncp.edu", "wrong-pass1")
        with self.assertRaises(AccountLockedError):
            self.c.auth.login("lockme@uncp.edu", "wrong-pass1")            # 5th failure locks
        with self.assertRaises(AccountLockedError):
            self.c.auth.login("lockme@uncp.edu", "Shuttle2026")            # correct password refused while locked
        self.clock.advance(14)
        with self.assertRaises(AccountLockedError):
            self.c.auth.login("lockme@uncp.edu", "Shuttle2026")            # still locked at 14 min
        self.clock.advance(2)
        self.assertEqual(self.c.auth.login("lockme@uncp.edu", "Shuttle2026").email, "lockme@uncp.edu")

    def test_ct_03_unknown_and_wrong_password_look_identical(self):
        with self.assertRaises(AuthenticationError) as a:
            self.c.auth.login("student@uncp.edu", "Wrong-pass-1")
        with self.assertRaises(AuthenticationError) as b:
            self.c.auth.login("nobody@uncp.edu", "Wrong-pass-1")
        self.assertEqual(a.exception.message, b.exception.message)


class ArrivalServiceComponentTest(ComponentCase):
    def test_ct_04_decision_table_rows_r1_to_r5(self):
        A = self.route_id("A")
        row = self.arrivals_row()                                                           # R4
        self.assertEqual((row["status"], [x["estimated"] for x in row["arrivals"]]), ("ON_SCHEDULE", ["2:08 PM", "2:38 PM", "3:08 PM"]))
        alert = self.c.alerts.report_delay({"route_id": str(A), "delay_minutes": "15", "message": "Traffic"}, self.admin_user)
        row = self.arrivals_row()                                                           # R5
        self.assertEqual((row["status"], row["label"], row["arrivals"][0]["estimated"]), ("DELAYED", "Delayed +15 min", "2:23 PM"))
        self.c.alerts.end(alert.id, self.admin_user)
        self.c.routes.disable(A, {"reason": "Test closure"}, self.admin_user)
        row = self.arrivals_row()                                                           # R1
        self.assertEqual((row["status"], row["arrivals"]), ("NOT_IN_SERVICE", []))
        self.c.routes.enable(A, self.admin_user)
        self.clock.set(at("23:30"))
        row = self.arrivals_row()                                                           # R3
        self.assertEqual((row["status"], row["next_service"]["label"]), ("NO_MORE_TODAY", "7:08 AM"))
        self.clock.set(at("12:00", "2026-10-25"))                                           # R2 (Sunday)
        self.assertEqual(self.arrivals_row()["status"], "NO_SERVICE_TODAY")

    def test_ct_05_time_at_stop_formula(self):
        """FR-3.3: time at stop = trip departure + cumulative travel minutes."""
        route = self.c.route_repo.find_by_id(self.route_id("A"))
        schedule = self.c.timetable.published_by_route(TEST_DATE)[route.id]
        times = self.c.timetable.times_at_stop(route, schedule, self.stop_id("Main Gate"))
        self.assertEqual((len(times), fmt12(times[0]), fmt12(times[-1])), (31, "7:08 AM", "10:08 PM"))
        self.assertEqual(self.c.timetable.times_at_stop(route, schedule, 99999), [])
        self.assertEqual(self.c.timetable.times_at_stop(route, None, self.stop_id("Main Gate")), [])

    def test_ct_06_unknown_stop_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self.c.arrivals.arrivals_at_stop(99999)


class AlertServiceComponentTest(ComponentCase):
    def test_ct_07_delay_lifecycle_duplicate_update_end_and_expiry(self):
        B = self.route_id("B")
        form = {"route_id": str(B), "delay_minutes": "10", "message": "Road work"}
        first = self.c.alerts.report_delay(form, self.admin_user)
        with self.assertRaises(ConflictError):
            self.c.alerts.report_delay(form, self.admin_user)                         # 3a duplicate delay
        updated = self.c.alerts.report_delay({**form, "delay_minutes": "25", "replace_existing": "1"}, self.admin_user)
        self.assertEqual((updated.id, updated.delay_minutes), (first.id, 25))
        self.assertEqual(len(self.c.alerts.list_active()), 1)
        self.c.alerts.end(first.id, self.admin_user)
        self.assertEqual(self.c.alerts.list_active(), [])
        ann = self.c.alerts.announce({"message": "Short notice", "expires_at": "2026-10-21T14:30"}, self.admin_user)
        self.assertEqual(len(self.c.alerts.list_active()), 1)
        self.clock.advance(31)
        self.assertEqual(self.c.alerts.list_active(), [], "alert expires automatically (BR-8)")
        self.assertEqual(ann.type, "INFO")

    def test_ct_08_validation_rules(self):
        B = str(self.route_id("B"))
        for bad in ({"route_id": B, "delay_minutes": "0", "message": "x"},
                    {"route_id": B, "delay_minutes": "181", "message": "x"},
                    {"route_id": B, "delay_minutes": "5", "message": ""},
                    {"route_id": "9999", "delay_minutes": "5", "message": "x"},
                    {"route_id": B, "delay_minutes": "5", "message": "x", "expires_at": "2026-10-21T10:00"}):
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.c.alerts.report_delay(bad, self.admin_user)


class RouteAndPlannerComponentTest(ComponentCase):
    def test_ct_09_disable_requires_reason_posts_alert_and_reroutes_finder(self):
        C = self.route_id("C")
        with self.assertRaises(ValidationError):
            self.c.routes.disable(C, {"reason": "   "}, self.admin_user)
        origin = self.stop_id("Student Center")
        before = self.c.planner.search(origin, "landmark:Walmart", self.admin_user)
        self.assertEqual([l["route_code"] for l in before["legs"]], ["A", "C"])
        self.c.routes.disable(C, {"reason": "Flooding"}, self.admin_user)
        self.assertEqual([a.type for a in self.c.alerts.list_active()], ["DISRUPTION"])
        after = self.c.planner.search(origin, "landmark:Walmart", self.admin_user)
        self.assertEqual(([l["route_code"] for l in after["legs"]], after["graph_cost"]), (["A", "B"], 36))
        with self.assertRaises(ConflictError):
            self.c.routes.disable(C, {"reason": "again"}, self.admin_user)
        self.c.routes.enable(C, self.admin_user)
        self.assertEqual(self.c.alerts.list_active(), [])
        again = self.c.planner.search(origin, "landmark:Walmart", self.admin_user)
        self.assertEqual([l["route_code"] for l in again["legs"]], ["A", "C"], "graph cache invalidated on enable")

    def test_ct_10_planner_validation(self):
        sc = self.stop_id("Student Center")
        for origin, dest in ((None, "stop:2"), ("abc", "stop:2"), (sc, None), (sc, ""), (sc, "landmark:Nowhere"),
                             (sc, f"stop:{sc}"), (99999, "stop:2")):
            with self.assertRaises(ValidationError, msg=f"{origin!r} -> {dest!r}"):
                self.c.planner.search(origin, dest, self.admin_user)

    def test_ct_11_stop_delete_protection(self):
        mg = self.stop_id("Main Gate")
        with self.assertRaises(ConflictError) as ctx:
            self.c.stops.delete(mg, self.admin_user)
        self.assertIn("Route A", ctx.exception.message)
        stop = self.c.stops.create({"name": "Disposable Stop"}, self.admin_user)
        self.c.stops.delete(stop.id, self.admin_user)
        with self.assertRaises(NotFoundError):
            self.c.stops.get(stop.id)


class ScheduleAndFleetComponentTest(ComponentCase):
    def form(self, route, **kw):
        base = {"route_id": str(route), "days_of_week": ["3"], "effective_from": "2026-08-17", "effective_to": "2026-12-11",
                "mode": "list", "trips": "09:00 10:00"}
        base.update(kw)
        return base

    def test_ct_12_publish_overlap_and_replacement_archives_old_version(self):
        A = self.route_id("A")
        draft = self.c.schedules.create_draft(self.form(A), self.admin_user)
        self.assertEqual(draft.status, "DRAFT")
        with self.assertRaises(ConflictError) as ctx:
            self.c.schedules.publish(draft.id, self.admin_user)                       # overlaps the seeded Route A schedule
        self.assertIn("overlaps published schedule", ctx.exception.message)
        e = self.c.routes.create({"code": "E", "name": "Extra", "color": "#DC2626", "description": "",
                                  "stops": [{"stop_id": str(self.stop_id("Student Center")), "minutes_from_prev": ""},
                                            {"stop_id": str(self.stop_id("Library")), "minutes_from_prev": "4"}]}, self.admin_user)
        d1 = self.c.schedules.create_draft(self.form(e.id), self.admin_user)
        published, warning = self.c.schedules.publish(d1.id, self.admin_user)
        self.assertEqual((published.status, warning), ("PUBLISHED", None))
        replacement, new_draft = self.c.schedules.update(d1.id, self.form(e.id, trips="08:00"), self.admin_user)
        self.assertTrue(new_draft)
        self.c.schedules.publish(replacement.id, self.admin_user)
        self.assertEqual(self.c.schedules.get(d1.id).status, "ARCHIVED")
        with self.assertRaises(ConflictError):
            self.c.schedules.delete(replacement.id, self.admin_user)                  # published cannot be deleted

    def test_ct_13_schedule_validation(self):
        A = self.route_id("A")
        for bad in (self.form(A, days_of_week=[]), self.form(A, effective_to="2026-01-01"),
                    self.form(A, trips=""), self.form(A, trips="25:00"),
                    self.form(A, mode="generate", first="07:00", last="22:00", frequency="4"),
                    self.form(A, mode="generate", first="10:00", last="09:00", frequency="30")):
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.c.schedules.validate(bad)

    def test_ct_14_assignment_conflicts_and_eligibility(self):
        base = {"route_id": str(self.route_id("A")), "shuttle_id": "1", "driver_id": "1", "service_date": "2026-12-01",
                "start_time": "07:00", "end_time": "15:00"}
        self.c.fleet.create_assignment(base, self.admin_user)
        with self.assertRaises(ConflictError) as ctx:                                  # same driver, overlapping window
            self.c.fleet.create_assignment({**base, "shuttle_id": "3", "start_time": "14:00", "end_time": "20:00"}, self.admin_user)
        self.assertIn("Driver J. Smith", ctx.exception.message)
        with self.assertRaises(ConflictError) as ctx:                                  # same shuttle, different driver
            self.c.fleet.create_assignment({**base, "driver_id": "2", "start_time": "10:00", "end_time": "11:00"}, self.admin_user)
        self.assertIn("Shuttle S-01", ctx.exception.message)
        self.c.fleet.create_assignment({**base, "start_time": "15:00", "end_time": "20:00"}, self.admin_user)   # adjacent is fine
        with self.assertRaises(ValidationError):
            self.c.fleet.create_assignment({**base, "service_date": "2026-12-02", "end_time": "07:00"}, self.admin_user)
        self.c.fleet.update_shuttle(4, {"vehicle_no": "S-04", "capacity": "16"}, self.admin_user)   # no in_service flag -> out of service
        with self.assertRaises(ValidationError):
            self.c.fleet.create_assignment({**base, "service_date": "2026-12-03", "shuttle_id": "4", "driver_id": "3"}, self.admin_user)


class StatisticsComponentTest(ComponentCase):
    def test_ct_15_usage_events_are_aggregated(self):
        student = self.c.user_repo.find_by_email("student@uncp.edu")
        for _ in range(3):
            self.c.audit.usage(student, "ROUTE_VIEW", route_id=self.route_id("A"))
        self.c.audit.usage(student, "ROUTE_VIEW", route_id=self.route_id("B"))
        self.c.audit.usage(student, "ROUTE_SEARCH", origin_stop_id=self.stop_id("Student Center"), destination_label="Walmart", path_found=True)
        s = self.c.statistics.summary("7d")
        self.assertTrue(s["has_data"])
        self.assertEqual([(r["code"], r["views"]) for r in s["top_routes"][:2]], [("A", 3), ("B", 1)])
        self.assertEqual((s["searches"], s["top_destinations"][0]["destination"]), (1, "Walmart"))
        self.assertIn("Route Finder searches,1", self.c.statistics.csv("7d"))
        with self.assertRaises(ValidationError):
            self.c.statistics.summary("custom", "2026-02-01", "2026-01-01")


if __name__ == "__main__":
    unittest.main()
