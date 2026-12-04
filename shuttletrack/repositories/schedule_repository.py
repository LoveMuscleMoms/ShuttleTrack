from ..models import Schedule
from ..timeutil import to_db
from .base import BaseRepository


class ScheduleRepository(BaseRepository):
    def _attach_trips(self, schedules):
        if not schedules:
            return schedules
        marks = ",".join("?" * len(schedules))
        rows = self.db.query(f"SELECT schedule_id, departure_time FROM trip WHERE schedule_id IN ({marks}) ORDER BY departure_time",
                             [s.id for s in schedules])
        by_id = {s.id: s for s in schedules}
        for r in rows:
            by_id[r["schedule_id"]].trips.append(r["departure_time"])
        return schedules

    def find_by_id(self, schedule_id):
        s = self._one("SELECT * FROM schedule WHERE schedule_id = ?", (schedule_id,), Schedule)
        return self._attach_trips([s])[0] if s else None

    def find_all(self, route_id=None):
        if route_id:
            rows = self._many("SELECT * FROM schedule WHERE route_id = ? ORDER BY status DESC, effective_from DESC",
                              (route_id,), Schedule)
        else:
            rows = self._many("SELECT * FROM schedule ORDER BY route_id, status DESC, effective_from DESC", (), Schedule)
        return self._attach_trips(rows)

    def find_published_for_date(self, date_str, dow):
        """Published schedules (with trips) in effect on a date (BR-4)."""
        rows = self._many(
            """SELECT * FROM schedule WHERE status = 'PUBLISHED' AND ? BETWEEN effective_from AND effective_to
               AND (',' || days_of_week || ',') LIKE ?""", (date_str, f"%,{dow},%"), Schedule)
        return self._attach_trips(rows)

    def find_published_by_route(self, route_id):
        return self._many("SELECT * FROM schedule WHERE route_id = ? AND status = 'PUBLISHED'", (route_id,), Schedule)

    def _replace_trips(self, schedule_id, trips):
        self.db.execute("DELETE FROM trip WHERE schedule_id = ?", (schedule_id,))
        for t in trips:
            self.db.execute("INSERT INTO trip (schedule_id, departure_time) VALUES (?, ?)", (schedule_id, t))

    def create(self, data, created_at, created_by=None, replaces_schedule_id=None):
        with self.db.transaction():
            new_id = self.db.execute(
                """INSERT INTO schedule (route_id, days_of_week, effective_from, effective_to, status,
                                         replaces_schedule_id, created_by, created_at)
                   VALUES (?, ?, ?, ?, 'DRAFT', ?, ?, ?)""",
                (data["route_id"], ",".join(map(str, data["days_of_week"])), data["effective_from"], data["effective_to"],
                 replaces_schedule_id, created_by, to_db(created_at)))
            self._replace_trips(new_id, data["trips"])
        return self.find_by_id(new_id)

    def update(self, schedule_id, data):
        with self.db.transaction():
            self.db.execute("UPDATE schedule SET days_of_week = ?, effective_from = ?, effective_to = ? WHERE schedule_id = ?",
                            (",".join(map(str, data["days_of_week"])), data["effective_from"], data["effective_to"], schedule_id))
            self._replace_trips(schedule_id, data["trips"])
        return self.find_by_id(schedule_id)

    def set_status(self, schedule_id, status, at=None):
        if status == Schedule.PUBLISHED:
            self.db.execute("UPDATE schedule SET status = ?, published_at = ? WHERE schedule_id = ?", (status, to_db(at), schedule_id))
        else:
            self.db.execute("UPDATE schedule SET status = ? WHERE schedule_id = ?", (status, schedule_id))

    def delete(self, schedule_id):
        self.db.execute("DELETE FROM schedule WHERE schedule_id = ?", (schedule_id,))
