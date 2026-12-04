"""Test harness: a fresh seeded database per test class, a FixedClock set to a
known campus time and Flask test clients that behave like browsers
(cookies + CSRF token)."""
import re
import tempfile
import unittest
from pathlib import Path

from shuttletrack import create_app
from shuttletrack.config import TestConfig
from shuttletrack.db import Database
from shuttletrack.security import PasswordHasher
from shuttletrack.seed import seed
from shuttletrack.timeutil import FixedClock, campus_to_instant, to_minutes

TEST_DATE = "2026-10-21"          # Wednesday
FAST_HASHER = PasswordHasher(n=2 ** 10)  # weaker cost only to keep tests fast


def at(hhmm, date=TEST_DATE):
    return campus_to_instant(date, to_minutes(hhmm))


class Browser:
    """Wraps the Flask test client: keeps the session cookie and sends the CSRF token on POST."""

    def __init__(self, app):
        self.client = app.test_client()

    def csrf(self):
        with self.client.session_transaction() as s:
            if "csrf" not in s:
                self.client.get("/login")
        with self.client.session_transaction() as s:
            return s["csrf"]

    def get(self, path, **kw):
        return self.client.get(path, **kw)

    def post(self, path, data=None, **kw):
        data = dict(data or {})
        data.setdefault("csrf_token", self.csrf())
        return self.client.post(path, data=data, **kw)

    def post_json(self, path, body):
        return self.client.post(path, json=body, headers={"X-CSRF-Token": self.csrf()})

    def login(self, email, password):
        self.get("/login")
        return self.post("/login", {"email": email, "password": password})

    @staticmethod
    def text(resp):
        return re.sub(r"\s+", " ", resp.get_data(as_text=True))


class AppTestCase(unittest.TestCase):
    start_time = "14:00"
    start_date = TEST_DATE

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        db_path = str(Path(cls._tmp.name) / "test.db")
        cls.db = Database(db_path)
        cls.clock = FixedClock(at(cls.start_time, cls.start_date))
        cls.ids = seed(cls.db, today=cls.start_date, now=cls.clock.now(), with_usage=False, hasher=FAST_HASHER)
        cls.app = create_app(TestConfig, clock=cls.clock, db=cls.db, overrides={"DATABASE": db_path})
        cls.app.extensions["container"].hasher.n = 2 ** 10
        cls.c = cls.app.extensions["container"]

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmp.cleanup()

    def setUp(self):
        self.clock.set(at(self.start_time, self.start_date))

    def browser(self):
        return Browser(self.app)

    def student(self):
        b = self.browser()
        r = b.login("student@uncp.edu", "Shuttle2026")
        assert r.status_code == 302, r.status_code
        return b

    def admin(self):
        b = self.browser()
        r = b.login("admin@uncp.edu", "Admin2026!")
        assert r.status_code == 302, r.status_code
        return b

    def stop_id(self, name):
        return self.ids["stop_ids"][name]

    def route_id(self, code):
        return self.ids["route_ids"][code]
