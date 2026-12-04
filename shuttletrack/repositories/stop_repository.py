from ..models import Stop
from .base import BaseRepository


class StopRepository(BaseRepository):
    def _attach_tags(self, stops):
        if not stops:
            return stops
        marks = ",".join("?" * len(stops))
        rows = self.db.query(f"SELECT stop_id, label FROM stop_landmark WHERE stop_id IN ({marks}) ORDER BY label",
                             [s.id for s in stops])
        by_id = {s.id: s for s in stops}
        for r in rows:
            by_id[r["stop_id"]].landmark_tags.append(r["label"])
        return stops

    def find_all(self):
        return self._attach_tags(self._many("SELECT * FROM stop ORDER BY name", (), Stop))

    def find_by_id(self, stop_id):
        stop = self._one("SELECT * FROM stop WHERE stop_id = ?", (stop_id,), Stop)
        return self._attach_tags([stop])[0] if stop else None

    def find_by_name(self, name):
        return self._one("SELECT * FROM stop WHERE name = ? COLLATE NOCASE", (name.strip(),), Stop)

    def find_by_landmark(self, label):
        """Stops tagged with a landmark such as "Walmart" (FR-5.1)."""
        return self._attach_tags(self._many(
            """SELECT s.* FROM stop s JOIN stop_landmark l ON l.stop_id = s.stop_id
               WHERE l.label = ? COLLATE NOCASE ORDER BY s.stop_id""", (label,), Stop))

    def find_landmarks(self):
        return [r["label"] for r in self.db.query("SELECT DISTINCT label FROM stop_landmark ORDER BY label COLLATE NOCASE")]

    def _save_tags(self, stop_id, tags):
        self.db.execute("DELETE FROM stop_landmark WHERE stop_id = ?", (stop_id,))
        for t in tags:
            self.db.execute("INSERT INTO stop_landmark (stop_id, label) VALUES (?, ?)", (stop_id, t))

    def create(self, data):
        with self.db.transaction():
            new_id = self.db.execute(
                "INSERT INTO stop (name, description, latitude, longitude) VALUES (?, ?, ?, ?)",
                (data["name"], data["description"], data["latitude"], data["longitude"]))
            self._save_tags(new_id, data["landmark_tags"])
        return self.find_by_id(new_id)

    def update(self, stop_id, data):
        with self.db.transaction():
            self.db.execute("UPDATE stop SET name = ?, description = ?, latitude = ?, longitude = ? WHERE stop_id = ?",
                            (data["name"], data["description"], data["latitude"], data["longitude"], stop_id))
            self._save_tags(stop_id, data["landmark_tags"])
        return self.find_by_id(stop_id)

    def delete(self, stop_id):
        self.db.execute("DELETE FROM stop WHERE stop_id = ?", (stop_id,))

    def find_routes_using_stop(self, stop_id):
        """Routes that serve the stop (FR-2.4, FR-7.5)."""
        return self.db.query(
            """SELECT r.route_id, r.code, r.name, r.color, r.status FROM route r
               JOIN route_stop rs ON rs.route_id = r.route_id WHERE rs.stop_id = ? ORDER BY r.code""", (stop_id,))

    def route_codes_by_stop(self):
        rows = self.db.query(
            """SELECT rs.stop_id, r.code FROM route_stop rs JOIN route r ON r.route_id = rs.route_id
               ORDER BY r.code""")
        out = {}
        for r in rows:
            out.setdefault(r["stop_id"], []).append(r["code"])
        return out
