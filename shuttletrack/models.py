"""Entity classes (SDD §5).

Each class maps one table row to an object and owns the business rules that
belong to that entity (e.g. Schedule.overlaps, Assignment.overlaps,
ServiceAlert.is_active). Repositories build them with `from_row`.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from .timeutil import from_db, to_minutes


@dataclass
class User:
    ROLE_STUDENT = "STUDENT"
    ROLE_ADMIN = "ADMIN"

    id: int
    full_name: str
    email: str
    password_hash: str
    role: str
    is_active: bool
    failed_attempts: int = 0
    locked_until: Optional[datetime] = None
    last_login: Optional[datetime] = None

    @classmethod
    def from_row(cls, r):
        return cls(r["user_id"], r["full_name"], r["email"], r["password_hash"], r["role"], bool(r["is_active"]),
                   r["failed_attempts"], from_db(r["locked_until"]), from_db(r["last_login"])) if r else None

    def is_admin(self):
        return self.role == self.ROLE_ADMIN

    def is_locked(self, now):
        return self.locked_until is not None and self.locked_until > now

    def to_public(self):
        """Never exposes the password hash."""
        return {"id": self.id, "fullName": self.full_name, "email": self.email, "role": self.role}


@dataclass
class Stop:
    id: int
    name: str
    description: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    landmark_tags: List[str] = field(default_factory=list)

    @classmethod
    def from_row(cls, r):
        return cls(r["stop_id"], r["name"], r["description"], r["latitude"], r["longitude"]) if r else None


@dataclass
class RouteStop:
    """A stop's position on a route (association class ROUTE_STOP)."""
    route_id: int
    stop_id: int
    stop_name: str
    sequence_no: int
    minutes_from_prev: int

    @classmethod
    def from_row(cls, r):
        return cls(r["route_id"], r["stop_id"], r["stop_name"], r["sequence_no"], r["minutes_from_prev"])


@dataclass
class Route:
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"

    id: int
    code: str
    name: str
    color: str
    description: Optional[str]
    is_loop: bool
    status: str
    disabled_reason: Optional[str] = None
    expected_restore_at: Optional[datetime] = None
    stops: List[RouteStop] = field(default_factory=list)

    @classmethod
    def from_row(cls, r):
        return cls(r["route_id"], r["code"], r["name"], r["color"], r["description"], bool(r["is_loop"]),
                   r["status"], r["disabled_reason"], from_db(r["expected_restore_at"])) if r else None

    def is_active(self):
        return self.status == self.ACTIVE

    def is_disabled(self):
        return self.status == self.DISABLED

    def cumulative_minutes(self):
        """stop_id → minutes from the first stop (FR-3.3)."""
        out, total = {}, 0
        for i, s in enumerate(self.stops):
            if i > 0:
                total += s.minutes_from_prev
            out[s.stop_id] = total
        return out

    def run_minutes(self):
        ride = sum(s.minutes_from_prev for s in self.stops[1:])
        return ride + (self.stops[0].minutes_from_prev if self.is_loop and self.stops else 0)

    def serves_stop(self, stop_id):
        return any(s.stop_id == stop_id for s in self.stops)

    def loop_back_minutes(self):
        return self.stops[0].minutes_from_prev if self.is_loop and self.stops else None


@dataclass
class Schedule:
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"

    id: int
    route_id: int
    days_of_week: List[int]
    effective_from: str
    effective_to: str
    status: str
    replaces_schedule_id: Optional[int] = None
    created_at: Optional[datetime] = None
    published_at: Optional[datetime] = None
    trips: List[str] = field(default_factory=list)     # 'HH:MM', ascending

    @classmethod
    def from_row(cls, r):
        if not r:
            return None
        days = [int(d) for d in r["days_of_week"].split(",") if d != ""]
        return cls(r["schedule_id"], r["route_id"], days, r["effective_from"], r["effective_to"], r["status"],
                   r["replaces_schedule_id"], from_db(r["created_at"]), from_db(r["published_at"]))

    def is_published(self):
        return self.status == self.PUBLISHED

    def runs_on(self, date_str, dow):
        return dow in self.days_of_week and self.effective_from <= date_str <= self.effective_to

    def overlaps(self, other):
        """FR-8.4: share a weekday and the date ranges intersect."""
        shares_day = bool(set(self.days_of_week) & set(other.days_of_week))
        return shares_day and self.effective_from <= other.effective_to and other.effective_from <= self.effective_to

    def departure_minutes(self):
        return sorted(to_minutes(t) for t in self.trips)


@dataclass
class Shuttle:
    id: int
    vehicle_no: str
    capacity: int
    in_service: bool

    @classmethod
    def from_row(cls, r):
        return cls(r["shuttle_id"], r["vehicle_no"], r["capacity"], bool(r["in_service"])) if r else None


@dataclass
class Driver:
    id: int
    full_name: str
    phone: str
    is_active: bool

    @classmethod
    def from_row(cls, r):
        return cls(r["driver_id"], r["full_name"], r["phone"], bool(r["is_active"])) if r else None


@dataclass
class Assignment:
    id: int
    route_id: int
    shuttle_id: int
    driver_id: int
    service_date: str
    start_time: str
    end_time: str
    route_code: str = ""
    vehicle_no: str = ""
    driver_name: str = ""

    @classmethod
    def from_row(cls, r):
        return cls(r["assignment_id"], r["route_id"], r["shuttle_id"], r["driver_id"], r["service_date"],
                   r["start_time"], r["end_time"], r.get("route_code", ""), r.get("vehicle_no", ""),
                   r.get("driver_name", "")) if r else None

    def overlaps(self, other):
        """BR-6 / FR-9.3: same date and the time windows intersect."""
        return (self.service_date == other.service_date
                and to_minutes(self.start_time) < to_minutes(other.end_time)
                and to_minutes(other.start_time) < to_minutes(self.end_time))

    def covers(self, minutes):
        return to_minutes(self.start_time) <= minutes < to_minutes(self.end_time)


@dataclass
class ServiceAlert:
    DELAY = "DELAY"
    DISRUPTION = "DISRUPTION"
    INFO = "INFO"

    id: int
    route_id: Optional[int]
    type: str
    delay_minutes: Optional[int]
    message: str
    starts_at: datetime
    expires_at: Optional[datetime]
    ended_at: Optional[datetime]
    created_by: Optional[int] = None
    route_code: Optional[str] = None
    route_name: Optional[str] = None

    @classmethod
    def from_row(cls, r):
        return cls(r["alert_id"], r["route_id"], r["type"], r["delay_minutes"], r["message"], from_db(r["starts_at"]),
                   from_db(r["expires_at"]), from_db(r["ended_at"]), r["created_by"], r.get("route_code"),
                   r.get("route_name")) if r else None

    def is_active(self, now):
        """FR-6.3 / BR-8: active from start until it expires or is ended."""
        return self.ended_at is None and self.starts_at <= now and (self.expires_at is None or self.expires_at > now)

    def is_delay(self):
        return self.type == self.DELAY


@dataclass
class UsageEvent:
    TYPES = ("LOGIN", "ROUTE_LIST_VIEW", "ROUTE_VIEW", "SCHEDULE_VIEW", "ROUTE_SEARCH")

    user_id: Optional[int]
    event_type: str
    created_at: datetime
    route_id: Optional[int] = None
    origin_stop_id: Optional[int] = None
    destination_label: Optional[str] = None
    path_found: Optional[bool] = None
