"""Supplementary tests for Assignment #4 (Software Testing).

These extend the 55 SRS acceptance tests with unit tests (validation, security
primitives, time helpers, errors, database), non-functional checks
(performance, security, reliability, compatibility/accessibility) and
negative / boundary system tests. Test names carry the IDs used in the report.
"""
import re
import sqlite3
import tempfile
import time
import unittest
from html.parser import HTMLParser
from pathlib import Path

from shuttletrack import create_app
from shuttletrack.config import Config
from shuttletrack.db import Database
from shuttletrack.errors import (AccountLockedError, AppError, AuthenticationError, ConflictError,
                                 ForbiddenError, NotFoundError, ValidationError)
from shuttletrack.security import PasswordHasher, new_csrf_token, tokens_match
from shuttletrack.seed import seed
from shuttletrack.services.auth_service import AuthService
from shuttletrack.services.timetable_service import TimetableService
from shuttletrack.timeutil import (FixedClock, campus_to_instant, dow_of, fmt12, to_db, to_hhmm, to_minutes)
from shuttletrack.validation import Validator
from tests.helpers import AppTestCase, Browser, FAST_HASHER, at


# --------------------------------------------------------------------------- unit: Validator
class ValidatorUnitTest(unittest.TestCase):
    def test_ut_v1_required_field_missing(self):
        v = Validator({"name": "  "}).required("name", "Name")
        self.assertEqual(v.errors, {"name": "Name is required."})
        self.assertFalse(v.ok)

    def test_ut_v2_integer_boundaries_for_delay_minutes(self):
        for value, ok in (("1", True), ("180", True), ("0", False), ("181", False), ("-5", False)):
            v = Validator({"m": value}).integer("m", "Delay minutes", 1, 180)
            self.assertEqual(v.ok, ok, f"value {value}")
        self.assertEqual(Validator({"m": "abc"}).integer("m", "Delay minutes", 1, 180).errors["m"],
                         "Delay minutes must be a whole number.")

    def test_ut_v3_latitude_longitude_ranges(self):
        self.assertTrue(Validator({"lat": "90", "lon": "-180"}).number("lat", "Latitude", -90, 90).number("lon", "Longitude", -180, 180).ok)
        self.assertFalse(Validator({"lat": "90.0001"}).number("lat", "Latitude", -90, 90).ok)
        self.assertFalse(Validator({"lon": "-180.5"}).number("lon", "Longitude", -180, 180).ok)
        self.assertEqual(Validator({"lat": "north"}).number("lat", "Latitude").errors["lat"], "Latitude must be a number.")

    def test_ut_v4_time_format(self):
        for good in ("00:00", "07:05", "23:59"):
            self.assertTrue(Validator({"t": good}).time("t", "Time").ok, good)
        for bad in ("24:00", "7:00", "12:60", "noon", "7:00pm"):
            self.assertFalse(Validator({"t": bad}).time("t", "Time").ok, bad)

    def test_ut_v5_date_format(self):
        self.assertTrue(Validator({"d": "2026-02-28"}).date("d", "Date").ok)
        for bad in ("2026-02-30", "21-10-2026", "2026/10/21", "tomorrow"):
            self.assertFalse(Validator({"d": bad}).date("d", "Date").ok, bad)

    def test_ut_v6_string_length_limits(self):
        self.assertFalse(Validator({"n": "ab"}).string("n", "Name", max_len=10, min_len=3).ok)
        self.assertFalse(Validator({"n": "x" * 11}).string("n", "Name", max_len=10).ok)
        self.assertTrue(Validator({"n": "x" * 10}).string("n", "Name", max_len=10).ok)

    def test_ut_v7_raise_if_invalid_collects_every_field(self):
        v = Validator({}).required("a", "A").required("b", "B")
        with self.assertRaises(ValidationError) as ctx:
            v.raise_if_invalid()
        self.assertEqual(set(ctx.exception.fields), {"a", "b"})
        self.assertEqual(ctx.exception.status, 400)


# --------------------------------------------------------------------------- unit: security primitives
class SecurityUnitTest(unittest.TestCase):
    def test_ut_s1_same_password_gives_different_salted_hashes(self):
        h = PasswordHasher(n=2 ** 10)
        a, b = h.hash("Shuttle2026"), h.hash("Shuttle2026")
        self.assertNotEqual(a, b)
        self.assertTrue(h.verify("Shuttle2026", a) and h.verify("Shuttle2026", b))

    def test_ut_s2_wrong_or_malformed_hash_never_verifies(self):
        h = PasswordHasher(n=2 ** 10)
        stored = h.hash("Shuttle2026")
        self.assertFalse(h.verify("shuttle2026", stored))
        for bad in ("", None, "plaintext", "md5$1$2$3$aa$bb", "scrypt$only$three$parts"):
            self.assertFalse(h.verify("Shuttle2026", bad), repr(bad))

    def test_ut_s3_default_hash_format_and_cost(self):
        stored = PasswordHasher().hash("Shuttle2026")
        alg, n, r, p, salt, key = stored.split("$")
        self.assertEqual((alg, int(n), int(r), int(p)), ("scrypt", 2 ** 14, 8, 1))
        self.assertEqual((len(salt), len(key)), (32, 128))
        self.assertNotIn("Shuttle2026", stored)

    def test_ut_s4_password_policy_boundaries(self):
        p = AuthService.password_problem
        self.assertIn("at least 8", p("abc1234"))          # 7 characters
        self.assertIsNone(p("abcdefg1"))                    # exactly 8, letter + digit
        self.assertIn("digit", p("abcdefgh"))
        self.assertIn("letter", p("12345678"))
        self.assertIn("at least 8", p(None))

    def test_ut_s5_csrf_comparison(self):
        t = new_csrf_token()
        self.assertTrue(tokens_match(t, t))
        self.assertFalse(tokens_match(t, new_csrf_token()))
        self.assertFalse(tokens_match("", ""))
        self.assertFalse(tokens_match(None, t))
        self.assertGreaterEqual(len(t), 32)


# --------------------------------------------------------------------------- unit: time helpers
class TimeUnitTest(unittest.TestCase):
    def test_ut_t1_twelve_hour_format(self):
        self.assertEqual([fmt12(m) for m in (0, 5, 720, 1145, 1439)],
                         ["12:00 AM", "12:05 AM", "12:00 PM", "7:05 PM", "11:59 PM"])
        self.assertEqual(fmt12(14 * 60 + 5), "2:05 PM")

    def test_ut_t2_minutes_round_trip_and_wrap(self):
        self.assertEqual(to_minutes("07:30"), 450)
        self.assertEqual(to_hhmm(450), "07:30")
        self.assertEqual(to_hhmm(1445), "00:05")

    def test_ut_t3_day_of_week_sunday_is_zero(self):
        self.assertEqual((dow_of("2026-10-25"), dow_of("2026-10-21"), dow_of("2026-10-24")), (0, 3, 6))

    def test_ut_t4_campus_time_respects_daylight_saving(self):
        self.assertEqual(to_db(campus_to_instant("2026-10-21", 14 * 60)), "2026-10-21T18:00:00Z")   # EDT (UTC-4)
        self.assertEqual(to_db(campus_to_instant("2026-11-02", 14 * 60)), "2026-11-02T19:00:00Z")   # EST (UTC-5)

    def test_ut_t5_trip_generation(self):
        trips = TimetableService.generate_trips("07:00", "22:00", 30)
        self.assertEqual((len(trips), trips[0], trips[-1]), (31, "07:00", "22:00"))
        self.assertEqual(TimetableService.generate_trips("07:00", "07:00", 30), ["07:00"])
        self.assertEqual(TimetableService.generate_trips("07:00", "07:29", 30), ["07:00"])

    def test_ut_t6_fixed_clock(self):
        c = FixedClock(at("14:00"))
        c.advance(30)
        self.assertEqual(to_db(c.now()), "2026-10-21T18:30:00Z")


# --------------------------------------------------------------------------- unit: error hierarchy
class ErrorHierarchyUnitTest(unittest.TestCase):
    def test_ut_e1_status_codes(self):
        got = {cls.__name__: cls("x").status if cls not in (NotFoundError, ForbiddenError) else cls().status
               for cls in (ValidationError, AuthenticationError, ForbiddenError, NotFoundError, ConflictError, AccountLockedError)}
        self.assertEqual(got, {"ValidationError": 400, "AuthenticationError": 401, "ForbiddenError": 403,
                               "NotFoundError": 404, "ConflictError": 409, "AccountLockedError": 423})
        self.assertTrue(all(issubclass(c, AppError) for c in (ValidationError, ConflictError, NotFoundError)))

    def test_ut_e2_error_payload_shape(self):
        d = ValidationError("Bad", fields={"email": "Required"}).to_dict()
        self.assertEqual(d, {"error": {"code": "VALIDATION_ERROR", "message": "Bad", "fields": {"email": "Required"}, "details": {}}})
        self.assertEqual(NotFoundError("Stop").message, "Stop not found.")


# --------------------------------------------------------------------------- unit: database layer
class DatabaseUnitTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Database(str(Path(self._tmp.name) / "unit.db"))
        self.db.create_schema()

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    def count(self, table="stop"):
        return self.db.scalar(f"SELECT count(*) FROM {table}")

    def test_ut_d1_transaction_commits(self):
        with self.db.transaction():
            self.db.execute("INSERT INTO stop (name) VALUES (?)", ("A",))
            self.db.execute("INSERT INTO stop (name) VALUES (?)", ("B",))
        self.assertEqual(self.count(), 2)

    def test_ut_d2_transaction_rolls_back_on_error(self):
        with self.assertRaises(RuntimeError):
            with self.db.transaction():
                self.db.execute("INSERT INTO stop (name) VALUES (?)", ("A",))
                raise RuntimeError("boom")
        self.assertEqual(self.count(), 0)

    def test_ut_d3_nested_transaction_rolls_back_everything(self):
        with self.assertRaises(RuntimeError):
            with self.db.transaction():
                self.db.execute("INSERT INTO stop (name) VALUES (?)", ("outer",))
                with self.db.transaction():
                    self.db.execute("INSERT INTO stop (name) VALUES (?)", ("inner",))
                    raise RuntimeError("boom")
        self.assertEqual(self.count(), 0)

    def test_ut_d4_email_unique_case_insensitive(self):
        sql = "INSERT INTO app_user (full_name, email, password_hash, created_at) VALUES (?, ?, 'h', 'now')"
        self.db.execute(sql, ("A", "Ada@uncp.edu"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("B", "ada@UNCP.edu"))

    def test_ut_d5_stop_in_use_cannot_be_deleted(self):
        s1 = self.db.execute("INSERT INTO stop (name) VALUES ('S1')")
        r1 = self.db.execute("INSERT INTO route (code, name) VALUES ('A', 'Loop')")
        self.db.execute("INSERT INTO route_stop (route_id, stop_id, sequence_no, minutes_from_prev) VALUES (?, ?, 1, 0)", (r1, s1))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM stop WHERE stop_id = ?", (s1,))

    def test_ut_d6_check_constraints_reject_bad_values(self):
        r1 = self.db.execute("INSERT INTO route (code, name) VALUES ('A', 'Loop')")
        with self.assertRaises(sqlite3.IntegrityError):    # delay 181
            self.db.execute("INSERT INTO service_alert (route_id, type, delay_minutes, message, starts_at) VALUES (?, 'DELAY', 181, 'm', 'now')", (r1,))
        with self.assertRaises(sqlite3.IntegrityError):    # role not STUDENT/ADMIN
            self.db.execute("INSERT INTO app_user (full_name, email, password_hash, role, created_at) VALUES ('x', 'x@uncp.edu', 'h', 'ROOT', 'now')")
        with self.assertRaises(sqlite3.IntegrityError):    # latitude 95
            self.db.execute("INSERT INTO stop (name, latitude) VALUES ('N', 95)")
        with self.assertRaises(sqlite3.IntegrityError):    # disabled route needs a reason (BR-7)
            self.db.execute("INSERT INTO route (code, name, status) VALUES ('Z', 'Z', 'DISABLED')")

    def test_ut_d7_sql_text_is_stored_as_data(self):
        self.db.execute("INSERT INTO stop (name) VALUES (?)", ("x'); DROP TABLE stop; --",))
        self.assertEqual(self.count(), 1)


# --------------------------------------------------------------------------- system: boundary and negative cases
class BoundaryNegativeSystemTest(AppTestCase):
    def test_st_b1_delay_boundaries_accepted_and_rejected(self):
        a = self.admin()
        B = self.route_id("B")

        def post(minutes, **kw):
            return a.post("/admin/alerts", {"form": "delay", "route_id": B, "delay_minutes": minutes,
                                            "message": "Boundary test", "replace_existing": "1", **kw})
        self.assertEqual(post(1).status_code, 302)
        self.assertEqual(post(180).status_code, 302)
        self.assertEqual(post(181).status_code, 400)
        self.assertEqual(post(-1).status_code, 400)
        self.assertEqual(post("abc").status_code, 400)

    def test_st_b2_delay_message_is_required(self):
        r = self.admin().post("/admin/alerts", {"form": "delay", "route_id": self.route_id("B"), "delay_minutes": 10, "message": " "})
        self.assertEqual(r.status_code, 400)

    def test_st_b3_unknown_landmark_and_unknown_stop_are_rejected(self):
        s = self.student()
        sc = self.stop_id("Student Center")
        for dest in ("landmark:Atlantis", "stop:99999", "garbage", "", "landmark:"):
            r = s.post_json("/api/finder/search", {"origin": sc, "destination": dest})
            self.assertEqual(r.status_code, 400, dest)
            self.assertIn("destination", r.get_json()["error"]["fields"])
        r = s.post_json("/api/finder/search", {"origin": "abc", "destination": f"stop:{sc}"})
        self.assertEqual(r.status_code, 400)

    def test_st_b4_arrivals_for_unknown_stop_is_404(self):
        r = self.student().get("/api/stops/99999/arrivals")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()["error"]["code"], "NOT_FOUND")

    def test_st_b5_estimates_are_always_labelled(self):
        s = self.student()
        mg = self.stop_id("Main Gate")
        self.assertIn("not live vehicle positions", s.get(f"/api/stops/{mg}/arrivals").get_json()["note"])
        self.assertIn("estimates", Browser.text(s.get(f"/stops/{mg}")).lower())

    def test_st_b6_disabled_route_never_has_times_or_finder_use(self):
        a, s = self.admin(), self.student()
        A = self.route_id("A")
        a.post(f"/admin/routes/{A}/disable", {"reason": "Boundary test"})
        arr = s.get(f"/api/stops/{self.stop_id('Main Gate')}/arrivals").get_json()
        row = next(r for r in arr["routes"] if r["route"]["code"] == "A")
        self.assertEqual((row["status"], row["arrivals"]), ("NOT_IN_SERVICE", []))
        f = s.post_json("/api/finder/search", {"origin": self.stop_id("Student Center"), "destination": "landmark:Walmart"}).get_json()
        self.assertTrue(all(l["route_code"] != "A" for l in f.get("legs", [])))
        a.post(f"/admin/routes/{A}/enable")

    def test_st_b7_finder_api_rejects_non_string_input_with_400(self):
        """DEF-01 regression: malformed JSON types must give HTTP 400, never a server error."""
        s = self.student()
        self.app.config["PROPAGATE_EXCEPTIONS"] = False      # behave like production: 500 page instead of re-raising
        try:
            for dest in ({"a": 1}, 5, ["stop:1"], True):
                r = s.post_json("/api/finder/search", {"origin": self.stop_id("Student Center"), "destination": dest})
                self.assertEqual(r.status_code, 400, f"destination={dest!r}")
                self.assertIn("destination", r.get_json()["error"]["fields"])
            r = s.post_json("/api/finder/search", ["not", "an", "object"])
            self.assertEqual(r.status_code, 400, "JSON body that is not an object")
        finally:
            self.app.config["PROPAGATE_EXCEPTIONS"] = None


# --------------------------------------------------------------------------- system: security
class SecuritySystemTest(AppTestCase):
    def test_st_s1_security_headers_present(self):
        h = self.student().get("/").headers
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(h["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        self.assertEqual(h["Cache-Control"], "no-store")

    def test_st_s2_health_endpoint_is_public(self):
        r = self.browser().get("/api/health")
        self.assertEqual((r.status_code, r.get_json()), (200, {"status": "ok"}))

    def test_st_s3_stored_xss_is_escaped(self):
        payload = "<script>alert(1)</script>"
        a = self.admin()
        a.post("/admin/stops/new", {"name": payload, "description": "<img src=x onerror=alert(1)>"})
        # A stop that is on no route is listed by the student Route Finder and by the admin pages.
        for browser, path in ((self.student(), "/finder"), (a, "/admin/stops"), (a, "/admin/audit")):
            html = browser.get(path).get_data(as_text=True)
            self.assertNotIn(payload, html, path)
            self.assertNotIn("<img src=x", html, path)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html, path)

    def test_st_s4_api_post_without_csrf_token_is_rejected(self):
        s = self.student()
        r = s.client.post("/api/finder/search", json={"origin": 1, "destination": "stop:2"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"]["code"], "CSRF")

    def test_st_s5_anonymous_user_is_sent_to_login(self):
        b = self.browser()
        for path in ("/admin/", "/admin/routes", "/routes/1", "/finder", "/alerts"):
            r = b.get(path)
            self.assertEqual(r.status_code, 302, path)
            self.assertIn("/login", r.headers["Location"], path)
        self.assertEqual(b.get("/api/stops").status_code, 401)

    def test_st_s6_unknown_pages_do_not_leak_internals(self):
        s = self.student()
        r = s.get("/no-such-page")
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("Traceback", r.get_data(as_text=True))
        r = s.get("/api/no-such-endpoint")
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (404, "NOT_FOUND"))
        self.assertEqual(s.get("/routes/99999").status_code, 404)

    def test_st_s7_oversized_request_is_refused(self):
        s = self.student()
        r = s.client.post("/login", data={"csrf_token": s.csrf(), "email": "x" * (200 * 1024), "password": "y"})
        self.assertEqual(r.status_code, 413)

    def test_st_s8_csrf_token_rotates_at_login(self):
        b = self.browser()
        before = b.csrf()
        b.login("student@uncp.edu", "Shuttle2026")
        self.assertNotEqual(before, b.csrf(), "a new session/token is issued on log-in (session fixation)")

    def test_st_s9_error_page_hides_exception_details(self):
        s = self.student()
        original = self.c.routes.list_for_students
        self.c.routes.list_for_students = lambda user: (_ for _ in ()).throw(RuntimeError("secret internal detail password=abc"))
        self.app.config["PROPAGATE_EXCEPTIONS"] = False
        try:
            r = s.get("/api/routes")
        finally:
            self.c.routes.list_for_students = original
            self.app.config["PROPAGATE_EXCEPTIONS"] = None
        self.assertEqual(r.status_code, 500)
        body = r.get_data(as_text=True)
        self.assertIn("Something went wrong", body)
        self.assertNotIn("secret internal detail", body)

    def test_st_s10_audit_failure_does_not_break_admin_action(self):
        a = self.admin()
        original = self.c.audit_repo.record
        self.c.audit_repo.record = lambda *args, **kw: (_ for _ in ()).throw(sqlite3.OperationalError("disk full"))
        try:
            with self.assertLogs("shuttletrack.services.audit_service", level="ERROR"):
                r = a.post("/admin/stops/new", {"name": "Audit Failure Stop"})
        finally:
            self.c.audit_repo.record = original
        self.assertEqual(r.status_code, 302)
        self.assertIsNotNone(self.db.one("SELECT 1 FROM stop WHERE name = 'Audit Failure Stop'"))

    def test_st_s11_passwords_are_not_echoed_on_failed_forms(self):
        r = self.browser().login("student@uncp.edu", "WrongPass99")
        self.assertNotIn("WrongPass99", r.get_data(as_text=True))
        b = self.browser()
        b.get("/register")
        r = b.post("/register", {"full_name": "Pw Test", "email": "pw@uncp.edu", "password": "Secret123", "confirm_password": "Secret999"})
        self.assertNotIn("Secret123", r.get_data(as_text=True))


class ProductionModeTest(unittest.TestCase):
    def test_st_s12_production_requires_a_real_secret_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                create_app(Config, overrides={"ENV": "production", "DATABASE": str(Path(tmp) / "p.db")})

    def test_st_s13_production_sets_hsts_and_secure_cookie(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(str(Path(tmp) / "p.db"))
            seed(db, with_usage=False, hasher=FAST_HASHER)
            app = create_app(Config, db=db, overrides={"ENV": "production", "SECRET_KEY": "x" * 40,
                                                       "SESSION_COOKIE_SECURE": True, "DATABASE": db.path})
            r = app.test_client().get("/login")
            self.assertIn("max-age=31536000", r.headers.get("Strict-Transport-Security", ""))
            self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
            self.assertTrue(app.config["SESSION_COOKIE_HTTPONLY"])
            db.close()


# --------------------------------------------------------------------------- system: performance
class PerformanceTest(AppTestCase):
    """NFR-PE-1/2/3: server-side response times (in-process, so network latency is excluded)."""
    RUNS = 50

    def timed(self, fn):
        samples = []
        for _ in range(self.RUNS):
            t0 = time.perf_counter()
            r = fn()
            samples.append(time.perf_counter() - t0)
            self.assertIn(r.status_code, (200, 302))
        samples.sort()
        return {"avg": sum(samples) / len(samples), "p95": samples[int(len(samples) * 0.95) - 1], "max": samples[-1]}

    def test_st_p1_page_and_api_read_latency(self):
        s = self.student()
        A, mg = self.route_id("A"), self.stop_id("Main Gate")
        cases = {
            "GET /": lambda: s.get("/"),
            "GET /routes/<id>": lambda: s.get(f"/routes/{A}"),
            "GET /schedules": lambda: s.get(f"/schedules?route={A}"),
            "GET /stops/<id>": lambda: s.get(f"/stops/{mg}"),
            "GET /api/routes": lambda: s.get("/api/routes"),
            "GET /api/stops/<id>/arrivals": lambda: s.get(f"/api/stops/{mg}/arrivals"),
            "GET /alerts": lambda: s.get("/alerts"),
        }
        for name, fn in cases.items():
            m = self.timed(fn)
            print(f"PERF {name:32s} avg={m['avg'] * 1000:7.1f} ms  p95={m['p95'] * 1000:7.1f} ms  max={m['max'] * 1000:7.1f} ms")
            self.assertLess(m["p95"], 1.0, f"{name} p95 must be <= 1 s (NFR-PE-2)")

    def test_st_p2_route_finder_end_to_end_latency(self):
        s = self.student()
        sc = self.stop_id("Student Center")
        m = self.timed(lambda: s.post_json("/api/finder/search", {"origin": sc, "destination": "landmark:Walmart"}))
        print(f"PERF POST /api/finder/search         avg={m['avg'] * 1000:7.1f} ms  p95={m['p95'] * 1000:7.1f} ms  max={m['max'] * 1000:7.1f} ms")
        self.assertLess(m["max"], 2.0, "NFR-PE-3")

    def test_st_p3_change_visible_to_students_immediately(self):
        """NFR-PE-5: an admin change is visible on the very next student request (limit: 60 s)."""
        a, s = self.admin(), self.student()
        t0 = time.perf_counter()
        a.post("/admin/alerts", {"form": "announcement", "message": "Visibility check", "expires_at": "2026-10-21T20:00"})
        self.assertIn("Visibility check", Browser.text(s.get("/partials/banner")))
        self.assertLess(time.perf_counter() - t0, 60)


# --------------------------------------------------------------------------- system: reliability
class ReliabilityTest(AppTestCase):
    def test_st_r1_database_backup_is_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "backup.db"
            target = sqlite3.connect(dest)
            self.db.connection().backup(target)
            target.close()
            copy = sqlite3.connect(dest)
            for table in ("app_user", "route", "stop", "route_stop", "schedule", "trip"):
                self.assertEqual(copy.execute(f"SELECT count(*) FROM {table}").fetchone()[0],
                                 self.db.scalar(f"SELECT count(*) FROM {table}"), table)
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            copy.close()

    def test_st_r2_wal_mode_and_foreign_keys_enabled(self):
        self.assertEqual(self.db.scalar("PRAGMA journal_mode").lower(), "wal")
        self.assertEqual(self.db.scalar("PRAGMA foreign_keys"), 1)

    def test_st_r3_failed_route_save_leaves_no_partial_data(self):
        a = self.admin()
        before = self.db.scalar("SELECT count(*) FROM route")
        from werkzeug.datastructures import MultiDict
        body = MultiDict([("code", "ZZ"), ("name", "Broken"), ("color", "#DC2626"), ("description", ""),
                          ("stop_id", self.stop_id("Main Gate")), ("minutes", ""),
                          ("stop_id", self.stop_id("Main Gate")), ("minutes", "5"), ("csrf_token", a.csrf())])  # same stop twice
        r = a.client.post("/admin/routes/new", data=body)
        self.assertIn(r.status_code, (400, 409))
        self.assertEqual(self.db.scalar("SELECT count(*) FROM route"), before)
        self.assertEqual(self.db.scalar("SELECT count(*) FROM route_stop WHERE route_id NOT IN (SELECT route_id FROM route)"), 0)

    def test_st_r4_session_survives_across_many_requests(self):
        s = self.student()
        for _ in range(100):
            self.assertEqual(s.get("/api/routes").status_code, 200)


# --------------------------------------------------------------------------- system: compatibility and accessibility (static checks)
class _LabelCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inputs, self.label_for = [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and a.get("type") not in ("hidden", "submit", "button"):
            self.inputs.append(a)
        if tag in ("select", "textarea"):
            self.inputs.append(a)
        if tag == "label" and a.get("for"):
            self.label_for.add(a["for"])


class CompatibilityAccessibilityTest(AppTestCase):
    PAGES = ("/login", "/register", "/finder", "/stops")

    def page(self, path):
        b = self.browser() if path in ("/login", "/register") else self.student()
        return b.get(path).get_data(as_text=True)

    def test_st_c1_pages_declare_language_charset_and_viewport(self):
        for p in self.PAGES:
            html = self.page(p)
            self.assertIn('<html lang="en">', html, p)
            self.assertIn('<meta charset="utf-8">', html, p)
            self.assertIn('name="viewport" content="width=device-width, initial-scale=1"', html, p)

    def test_st_c2_stylesheet_has_mobile_breakpoints(self):
        css = Path(__file__).resolve().parent.parent.joinpath("shuttletrack/static/styles.css").read_text()
        widths = [int(w) for w in re.findall(r"@media \(max-width: (\d+)px\)", css)]
        self.assertTrue(widths and min(widths) <= 560, widths)

    def test_st_c3_every_form_control_has_a_label(self):
        for p in self.PAGES:
            parser = _LabelCollector()
            parser.feed(self.page(p))
            for ctl in parser.inputs:
                self.assertTrue(ctl.get("id") in parser.label_for or ctl.get("aria-label"), f"{p}: control without label {ctl}")

    def test_st_c4_pages_have_skip_link_and_main_landmark(self):
        for p in self.PAGES:
            html = self.page(p)
            self.assertIn('class="skip-link"', html, p)
            self.assertIn('id="main"', html, p)

    def test_st_c5_pages_work_without_external_resources(self):
        for p in self.PAGES:
            self.assertIsNone(re.search(r'(src|href)="https?://', self.page(p)), f"{p} loads an external resource")

    def test_st_c6_status_is_text_not_colour_only(self):
        html = self.student().get("/").get_data(as_text=True)
        self.assertRegex(html, r'class="badge [a-z]+">(Active|Delayed|Not in service)')


if __name__ == "__main__":
    unittest.main()
