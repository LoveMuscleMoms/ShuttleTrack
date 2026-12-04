"""Campus-time helpers (SRS §2.4: all schedules are in America/New_York).

Times of day are handled as integer minutes after midnight so that ETA
arithmetic is exact (NFR-QA-5). Instants are stored in the database as UTC
ISO-8601 text ending in "Z" (DB-4).
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CAMPUS_TZ = ZoneInfo("America/New_York")
SERVICE_DAY_END = 23 * 60          # service day 07:00–23:00 (glossary)
WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
WEEKDAYS_SHORT = [d[:3] for d in WEEKDAYS]


class SystemClock:
    """Real time. Tests use FixedClock so that time-based rules are repeatable."""

    def now(self):
        return datetime.now(timezone.utc)


class FixedClock:
    def __init__(self, instant):
        self.instant = instant

    def now(self):
        return self.instant

    def set(self, instant):
        self.instant = instant

    def advance(self, minutes):
        self.instant = self.instant + timedelta(minutes=minutes)


@dataclass(frozen=True)
class CampusDay:
    date: str      # YYYY-MM-DD
    dow: int       # 0 = Sunday … 6 = Saturday
    minutes: int   # minute of the day


def campus_day(instant):
    local = instant.astimezone(CAMPUS_TZ)
    return CampusDay(local.date().isoformat(), (local.weekday() + 1) % 7, local.hour * 60 + local.minute)


def dow_of(date_str):
    return (date.fromisoformat(date_str).weekday() + 1) % 7


def add_days(date_str, n):
    return (date.fromisoformat(date_str) + timedelta(days=n)).isoformat()


def campus_to_instant(date_str, minutes):
    d = date.fromisoformat(date_str)
    local = datetime(d.year, d.month, d.day, minutes // 60, minutes % 60, tzinfo=CAMPUS_TZ)
    return local.astimezone(timezone.utc)


def to_db(instant):
    """UTC instant → '2026-10-21T18:00:00Z' (sortable text)."""
    if instant is None:
        return None
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_db(text):
    if not text:
        return None
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def parse_local_datetime(text):
    """'2026-10-21T16:30' typed in a datetime-local field (campus time) → UTC instant."""
    local = datetime.fromisoformat(text)
    if local.tzinfo is None:
        local = local.replace(tzinfo=CAMPUS_TZ)
    return local.astimezone(timezone.utc)


def to_minutes(hhmm):
    h, m = str(hhmm).split(":")[:2]
    return int(h) * 60 + int(m)


def to_hhmm(minutes):
    m = minutes % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def fmt12(minutes):
    """845 → '2:05 PM' (SRS §6.2 12-hour display)."""
    m = minutes % 1440
    h = m // 60
    return f"{12 if h % 12 == 0 else h % 12}:{m % 60:02d} {'AM' if h < 12 else 'PM'}"


def fmt_instant(instant):
    """UTC instant → '10/21/2026 2:05 PM' in campus time (MM/DD/YYYY, SRS §6.2)."""
    if instant is None:
        return "—"
    local = instant.astimezone(CAMPUS_TZ)
    return f"{local:%m/%d/%Y} {fmt12(local.hour * 60 + local.minute)}"


def fmt_date(date_str):
    d = date.fromisoformat(date_str)
    return f"{d:%m/%d/%Y}"
