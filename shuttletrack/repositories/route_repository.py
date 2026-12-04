from ..models import Route, RouteStop
from ..timeutil import to_db
from .base import BaseRepository


class RouteRepository(BaseRepository):
    def _attach_stops(self, routes):
        """Loads every route's ordered stops in one query (no N+1)."""
        if not routes:
            return routes
        marks = ",".join("?" * len(routes))
        rows = self.db.query(
            f"""SELECT rs.*, s.name AS stop_name FROM route_stop rs JOIN stop s ON s.stop_id = rs.stop_id
                WHERE rs.route_id IN ({marks}) ORDER BY rs.route_id, rs.sequence_no""", [r.id for r in routes])
        by_id = {r.id: r for r in routes}
        for row in rows:
            by_id[row["route_id"]].stops.append(RouteStop.from_row(row))
        return routes

    def find_all(self, active_only=False):
        where = "WHERE status = 'ACTIVE'" if active_only else ""
        # Active routes by code, disabled routes last (UC-03 step 4).
        return self._attach_stops(self._many(
            f"SELECT * FROM route {where} ORDER BY (status = 'DISABLED'), code COLLATE NOCASE", (), Route))

    def find_by_id(self, route_id):
        route = self._one("SELECT * FROM route WHERE route_id = ?", (route_id,), Route)
        return self._attach_stops([route])[0] if route else None

    def find_by_code(self, code):
        return self._one("SELECT * FROM route WHERE code = ? COLLATE NOCASE", (code,), Route)

    def _replace_stops(self, route_id, stops):
        self.db.execute("DELETE FROM route_stop WHERE route_id = ?", (route_id,))
        for i, s in enumerate(stops, start=1):
            self.db.execute("INSERT INTO route_stop (route_id, stop_id, sequence_no, minutes_from_prev) VALUES (?, ?, ?, ?)",
                            (route_id, s["stop_id"], i, s["minutes_from_prev"]))

    def create(self, data):
        with self.db.transaction():
            new_id = self.db.execute(
                "INSERT INTO route (code, name, color, description, is_loop) VALUES (?, ?, ?, ?, ?)",
                (data["code"], data["name"], data["color"], data["description"], int(data["is_loop"])))
            self._replace_stops(new_id, data["stops"])
        return self.find_by_id(new_id)

    def update(self, route_id, data):
        with self.db.transaction():
            self.db.execute("UPDATE route SET code = ?, name = ?, color = ?, description = ?, is_loop = ? WHERE route_id = ?",
                            (data["code"], data["name"], data["color"], data["description"], int(data["is_loop"]), route_id))
            self._replace_stops(route_id, data["stops"])
        return self.find_by_id(route_id)

    def set_status(self, route_id, status, reason=None, expected_restore_at=None):
        self.db.execute("UPDATE route SET status = ?, disabled_reason = ?, expected_restore_at = ? WHERE route_id = ?",
                        (status, reason, to_db(expected_restore_at), route_id))

    def dependants(self, route_id):
        """Records deleted together with the route (shown in the FR-7.3 confirmation)."""
        return self.db.one(
            """SELECT (SELECT count(*) FROM schedule WHERE route_id = ?)      AS schedules,
                      (SELECT count(*) FROM assignment WHERE route_id = ?)    AS assignments,
                      (SELECT count(*) FROM service_alert WHERE route_id = ?) AS alerts""",
            (route_id, route_id, route_id))

    def delete(self, route_id):
        self.db.execute("DELETE FROM route WHERE route_id = ?", (route_id,))   # cascades (DB-3)
