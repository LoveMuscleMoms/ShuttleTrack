from ..models import Assignment, Driver, Shuttle
from .base import BaseRepository


class ShuttleRepository(BaseRepository):
    def find_all(self):
        return self._many("SELECT * FROM shuttle ORDER BY vehicle_no", (), Shuttle)

    def find_by_id(self, shuttle_id):
        return self._one("SELECT * FROM shuttle WHERE shuttle_id = ?", (shuttle_id,), Shuttle)

    def find_by_vehicle_no(self, vehicle_no):
        return self._one("SELECT * FROM shuttle WHERE vehicle_no = ? COLLATE NOCASE", (vehicle_no,), Shuttle)

    def create(self, d):
        return self.find_by_id(self.db.execute("INSERT INTO shuttle (vehicle_no, capacity, in_service) VALUES (?, ?, ?)",
                                               (d["vehicle_no"], d["capacity"], int(d["in_service"]))))

    def update(self, shuttle_id, d):
        self.db.execute("UPDATE shuttle SET vehicle_no = ?, capacity = ?, in_service = ? WHERE shuttle_id = ?",
                        (d["vehicle_no"], d["capacity"], int(d["in_service"]), shuttle_id))
        return self.find_by_id(shuttle_id)


class DriverRepository(BaseRepository):
    def find_all(self):
        return self._many("SELECT * FROM driver ORDER BY full_name", (), Driver)

    def find_by_id(self, driver_id):
        return self._one("SELECT * FROM driver WHERE driver_id = ?", (driver_id,), Driver)

    def create(self, d):
        return self.find_by_id(self.db.execute("INSERT INTO driver (full_name, phone, is_active) VALUES (?, ?, ?)",
                                               (d["full_name"], d["phone"], int(d["is_active"]))))

    def update(self, driver_id, d):
        self.db.execute("UPDATE driver SET full_name = ?, phone = ?, is_active = ? WHERE driver_id = ?",
                        (d["full_name"], d["phone"], int(d["is_active"]), driver_id))
        return self.find_by_id(driver_id)


_SELECT = """SELECT a.*, r.code AS route_code, s.vehicle_no, d.full_name AS driver_name
             FROM assignment a
             JOIN route r ON r.route_id = a.route_id
             JOIN shuttle s ON s.shuttle_id = a.shuttle_id
             JOIN driver d ON d.driver_id = a.driver_id"""


class AssignmentRepository(BaseRepository):
    def find_by_date(self, date_str):
        return self._many(f"{_SELECT} WHERE a.service_date = ? ORDER BY a.start_time, r.code", (date_str,), Assignment)

    def find_by_id(self, assignment_id):
        return self._one(f"{_SELECT} WHERE a.assignment_id = ?", (assignment_id,), Assignment)

    def find_conflicts(self, service_date, start_time, end_time, shuttle_id, driver_id):
        """Same date, same shuttle or driver, overlapping window (FR-9.3, BR-6)."""
        return self._many(
            f"""{_SELECT} WHERE a.service_date = ? AND a.start_time < ? AND ? < a.end_time
                AND (a.shuttle_id = ? OR a.driver_id = ?) ORDER BY a.start_time""",
            (service_date, end_time, start_time, shuttle_id, driver_id), Assignment)

    def create(self, d, created_by=None):
        new_id = self.db.execute(
            """INSERT INTO assignment (route_id, shuttle_id, driver_id, service_date, start_time, end_time, created_by)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (d["route_id"], d["shuttle_id"], d["driver_id"], d["service_date"], d["start_time"], d["end_time"], created_by))
        return self.find_by_id(new_id)

    def delete(self, assignment_id):
        self.db.execute("DELETE FROM assignment WHERE assignment_id = ?", (assignment_id,))
