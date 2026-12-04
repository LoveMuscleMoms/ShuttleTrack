"""Database reset + sample data (DB-5, BR-2).

    python -m shuttletrack.seed

Creates 4 routes, 16 stops, full weekday schedules, a small fleet and two
accounts. Administrator accounts are created only here, never by public
registration (BR-2).
"""
import random
from datetime import datetime, timedelta, timezone

from .config import Config
from .db import Database
from .security import PasswordHasher
from .services.timetable_service import TimetableService
from .timeutil import add_days, campus_day, to_db

ADMIN = ("Transportation Admin", "admin@uncp.edu", "Admin2026!")
STUDENT = ("Sample Student", "student@uncp.edu", "Shuttle2026")

STOPS = [  # name, description, latitude, longitude, landmark tags
    ("Student Center", "Main campus hub, front entrance", 34.6889, -79.2003, []),
    ("Library", "Mary Livermore Library", 34.6896, -79.2018, []),
    ("Main Gate", "University entrance at Prospect Rd", 34.6862, -79.1981, []),
    ("Residence Hall Quad", "Between the North and South halls", 34.6912, -79.1995, []),
    ("Science Building", "Oxendine Science Building", 34.6901, -79.2031, []),
    ("Athletics Complex", "Stadium and field house", 34.6935, -79.2042, ["Stadium"]),
    ("Health Center", "Student Health Services", 34.6879, -79.2040, []),
    ("Fine Arts Center", "Givens Performing Arts Center", 34.6871, -79.2024, []),
    ("Downtown Pembroke", "Main St at Union Chapel Rd", 34.6827, -79.1951, ["Downtown"]),
    ("Hwy 711 Plaza", "Shopping plaza on NC-711", 34.6763, -79.1812, []),
    ("Medical Plaza", "Clinics on Third St", 34.6721, -79.1770, ["Pharmacy"]),
    ("Walmart Supercenter", "Walmart, front entrance", 34.6685, -79.1702, ["Walmart"]),
    ("Pembroke Town Hall", "Town Hall bus shelter", 34.6809, -79.1934, []),
    ("Food Lion", "Food Lion grocery store", 34.6741, -79.1856, ["Food Lion", "Groceries"]),
    ("Park & Ride Lot", "I-95 / US-74 park-and-ride", 34.6523, -79.1302, []),
    ("Regional Airport", "Lumberton Regional Airport terminal", 34.6100, -79.0594, ["Airport"]),
]

ROUTES = [  # code, name, color, description, is_loop, [(stop, minutes_from_prev)]
    ("A", "Campus Loop", "#1D4ED8", "Circulates around the main campus every 30 minutes", True,
     [("Student Center", 4), ("Library", 4), ("Main Gate", 4), ("Residence Hall Quad", 5), ("Science Building", 3),
      ("Athletics Complex", 4), ("Health Center", 3), ("Fine Arts Center", 3)]),
    ("B", "Walmart", "#B45309", "Library to Walmart via downtown and Hwy 711", False,
     [("Library", 0), ("Downtown Pembroke", 9), ("Hwy 711 Plaza", 8), ("Medical Plaza", 4), ("Walmart Supercenter", 6)]),
    ("C", "Food Lion", "#047857", "Main Gate to Food Lion and Walmart", False,
     [("Main Gate", 0), ("Pembroke Town Hall", 6), ("Food Lion", 7), ("Walmart Supercenter", 5)]),
    ("D", "Airport", "#7C3AED", "Main Gate to the regional airport", False,
     [("Main Gate", 0), ("Park & Ride Lot", 12), ("Regional Airport", 25)]),
]

SCHEDULES = [  # route, days (0 = Sunday), first, last, frequency
    ("A", [1, 2, 3, 4, 5], "07:00", "22:00", 30),
    ("A", [6], "10:00", "18:00", 60),
    ("B", [1, 2, 3, 4, 5, 6], "08:00", "20:00", 60),
    ("C", [1, 2, 3, 4, 5], "08:15", "20:15", 45),
    ("D", [0, 1, 2, 3, 4, 5], "06:30", "18:30", 240),
]

SHUTTLES = [("S-01", 24), ("S-02", 24), ("S-03", 16), ("S-04", 16)]
DRIVERS = [("J. Smith", "910-555-0101"), ("R. Lee", "910-555-0102"), ("K. Diaz", "910-555-0103"), ("M. Locklear", "910-555-0104")]
ASSIGNMENTS = [("A", 1, 1, "07:00", "15:00"), ("B", 2, 2, "08:00", "16:00"), ("D", 4, 3, "06:30", "14:30"), ("A", 1, 4, "15:00", "23:00")]


def seed(db, today=None, now=None, with_usage=True, hasher=None):
    now = now or datetime.now(timezone.utc)
    today = today or campus_day(now).date
    hasher = hasher or PasswordHasher()
    stamp = to_db(now)
    db.create_schema()
    with db.transaction():
        admin_id = db.execute("INSERT INTO app_user (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'ADMIN', ?)",
                              (ADMIN[0], ADMIN[1], hasher.hash(ADMIN[2]), stamp))
        student_id = db.execute("INSERT INTO app_user (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'STUDENT', ?)",
                                (STUDENT[0], STUDENT[1], hasher.hash(STUDENT[2]), stamp))
        stop_ids = {}
        for name, desc, lat, lng, tags in STOPS:
            sid = db.execute("INSERT INTO stop (name, description, latitude, longitude) VALUES (?, ?, ?, ?)", (name, desc, lat, lng))
            stop_ids[name] = sid
            for t in tags:
                db.execute("INSERT INTO stop_landmark (stop_id, label) VALUES (?, ?)", (sid, t))
        route_ids = {}
        for code, name, color, desc, is_loop, stops in ROUTES:
            rid = db.execute("INSERT INTO route (code, name, color, description, is_loop) VALUES (?, ?, ?, ?, ?)",
                             (code, name, color, desc, int(is_loop)))
            route_ids[code] = rid
            for seq, (stop, minutes) in enumerate(stops, start=1):
                db.execute("INSERT INTO route_stop (route_id, stop_id, sequence_no, minutes_from_prev) VALUES (?, ?, ?, ?)",
                           (rid, stop_ids[stop], seq, minutes))
        for code, days, first, last, freq in SCHEDULES:
            sch = db.execute(
                """INSERT INTO schedule (route_id, days_of_week, effective_from, effective_to, status, created_by, created_at, published_at)
                   VALUES (?, ?, ?, ?, 'PUBLISHED', ?, ?, ?)""",
                (route_ids[code], ",".join(map(str, days)), add_days(today, -60), add_days(today, 120), admin_id, stamp, stamp))
            for t in TimetableService.generate_trips(first, last, freq):
                db.execute("INSERT INTO trip (schedule_id, departure_time) VALUES (?, ?)", (sch, t))
        for no, cap in SHUTTLES:
            db.execute("INSERT INTO shuttle (vehicle_no, capacity) VALUES (?, ?)", (no, cap))
        for name, phone in DRIVERS:
            db.execute("INSERT INTO driver (full_name, phone) VALUES (?, ?)", (name, phone))
        for code, shuttle, driver, start, end in ASSIGNMENTS:
            db.execute("""INSERT INTO assignment (route_id, shuttle_id, driver_id, service_date, start_time, end_time, created_by)
                          VALUES (?, ?, ?, ?, ?, ?, ?)""", (route_ids[code], shuttle, driver, today, start, end, admin_id))
        if with_usage:
            # A week of sample usage so the Statistics page has data to show.
            rnd = random.Random(2920)
            def ago():
                return to_db(now - timedelta(minutes=rnd.randint(30, 6 * 24 * 60)))
            for code, n in {"A": 50, "B": 30, "C": 18, "D": 9}.items():
                for _ in range(n):
                    db.execute("INSERT INTO usage_event (user_id, event_type, route_id, created_at) VALUES (?, 'ROUTE_VIEW', ?, ?)",
                               (student_id, route_ids[code], ago()))
            for label, n in {"Walmart": 22, "Food Lion": 12, "Airport": 6, "Library": 4}.items():
                for _ in range(n):
                    db.execute("""INSERT INTO usage_event (user_id, event_type, origin_stop_id, destination_label, path_found, created_at)
                                  VALUES (?, 'ROUTE_SEARCH', ?, ?, 1, ?)""", (student_id, stop_ids["Student Center"], label, ago()))
    return {"admin_id": admin_id, "student_id": student_id, "stop_ids": stop_ids, "route_ids": route_ids}


if __name__ == "__main__":
    database = Database(Config.DATABASE)
    seed(database)
    print(f"Database created at {Config.DATABASE}")
    print(f"  Administrator: {ADMIN[1]} / {ADMIN[2]}")
    print(f"  Student:       {STUDENT[1]} / {STUDENT[2]}")
