import json

from ..timeutil import to_db
from .base import BaseRepository


class UsageEventRepository(BaseRepository):
    def record(self, event):
        self.db.execute(
            """INSERT INTO usage_event (user_id, event_type, route_id, origin_stop_id, destination_label, path_found, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (event.user_id, event.event_type, event.route_id, event.origin_stop_id, event.destination_label,
             None if event.path_found is None else int(event.path_found), to_db(event.created_at)))

    def top_routes(self, start, end, limit=5):
        return self.db.query(
            """SELECT r.route_id, r.code, r.name, count(*) AS views FROM usage_event e JOIN route r ON r.route_id = e.route_id
               WHERE e.event_type = 'ROUTE_VIEW' AND e.created_at >= ? AND e.created_at < ?
               GROUP BY r.route_id ORDER BY views DESC, r.code LIMIT ?""", (to_db(start), to_db(end), limit))

    def top_destinations(self, start, end, limit=5):
        return self.db.query(
            """SELECT destination_label AS destination, count(*) AS searches FROM usage_event
               WHERE event_type = 'ROUTE_SEARCH' AND created_at >= ? AND created_at < ? AND destination_label IS NOT NULL
               GROUP BY destination_label ORDER BY searches DESC, destination_label LIMIT ?""", (to_db(start), to_db(end), limit))

    def count_by_type(self, event_type, start, end):
        return self.db.scalar("SELECT count(*) FROM usage_event WHERE event_type = ? AND created_at >= ? AND created_at < ?",
                              (event_type, to_db(start), to_db(end)))

    def count_events(self, start, end):
        return self.db.scalar("SELECT count(*) FROM usage_event WHERE created_at >= ? AND created_at < ?", (to_db(start), to_db(end)))

    def count_active_users(self, since):
        return self.db.scalar("SELECT count(DISTINCT user_id) FROM usage_event WHERE user_id IS NOT NULL AND created_at >= ?",
                              (to_db(since),))


class AuditLogRepository(BaseRepository):
    def record(self, user_id, action, entity_type, entity_id, details, at):
        self.db.execute(
            "INSERT INTO audit_log (user_id, action, entity_type, entity_id, details, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, action, entity_type, entity_id, json.dumps(details) if details else None, to_db(at)))

    def find_recent(self, limit=100):
        return self.db.query(
            """SELECT l.*, u.full_name AS user_name FROM audit_log l LEFT JOIN app_user u ON u.user_id = l.user_id
               ORDER BY l.created_at DESC, l.audit_id DESC LIMIT ?""", (limit,))

    def purge_older_than(self, cutoff):
        return self.db.execute("DELETE FROM audit_log WHERE created_at < ?", (to_db(cutoff),))
