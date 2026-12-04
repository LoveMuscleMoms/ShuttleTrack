from ..models import ServiceAlert
from ..timeutil import to_db
from .base import BaseRepository

_SELECT = """SELECT a.*, r.code AS route_code, r.name AS route_name
             FROM service_alert a LEFT JOIN route r ON r.route_id = a.route_id"""
_ACTIVE = "a.ended_at IS NULL AND a.starts_at <= :now AND (a.expires_at IS NULL OR a.expires_at > :now)"


class AlertRepository(BaseRepository):
    def find_active(self, now):
        """Active alerts, newest first (FR-6.2). Expired alerts drop out automatically (FR-6.3)."""
        return self._many(f"{_SELECT} WHERE {_ACTIVE} ORDER BY a.starts_at DESC, a.alert_id DESC",
                          {"now": to_db(now)}, ServiceAlert)

    def find_active_for_route(self, route_id, now):
        return self._many(f"{_SELECT} WHERE {_ACTIVE} AND a.route_id = :rid ORDER BY a.starts_at DESC",
                          {"now": to_db(now), "rid": route_id}, ServiceAlert)

    def find_active_delay(self, route_id, now):
        return self._one(f"{_SELECT} WHERE {_ACTIVE} AND a.route_id = :rid AND a.type = 'DELAY' ORDER BY a.starts_at DESC LIMIT 1",
                         {"now": to_db(now), "rid": route_id}, ServiceAlert)

    def find_recent(self, limit=100):
        return self._many(f"{_SELECT} ORDER BY a.starts_at DESC, a.alert_id DESC LIMIT ?", (limit,), ServiceAlert)

    def find_by_id(self, alert_id):
        return self._one(f"{_SELECT} WHERE a.alert_id = ?", (alert_id,), ServiceAlert)

    def create(self, route_id, type_, delay_minutes, message, starts_at, expires_at, created_by):
        new_id = self.db.execute(
            """INSERT INTO service_alert (route_id, type, delay_minutes, message, starts_at, expires_at, created_by)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (route_id, type_, delay_minutes, message, to_db(starts_at), to_db(expires_at), created_by))
        return self.find_by_id(new_id)

    def update(self, alert_id, delay_minutes, message, expires_at):
        self.db.execute("UPDATE service_alert SET delay_minutes = ?, message = ?, expires_at = ? WHERE alert_id = ?",
                        (delay_minutes, message, to_db(expires_at), alert_id))
        return self.find_by_id(alert_id)

    def end(self, alert_id, at):
        self.db.execute("UPDATE service_alert SET ended_at = ? WHERE alert_id = ? AND ended_at IS NULL", (to_db(at), alert_id))

    def end_disruptions(self, route_id, at):
        """Ends a route's open Disruption alert when it is re-enabled (FR-11.3)."""
        self.db.execute("UPDATE service_alert SET ended_at = ? WHERE route_id = ? AND type = 'DISRUPTION' AND ended_at IS NULL",
                        (to_db(at), route_id))
