"""FleetService – shuttles, drivers and assignments (UC-12; FR-9.1 – FR-9.5, BR-6)."""
import re

from ..errors import ConflictError, NotFoundError, ValidationError
from ..validation import Validator

PHONE_RE = re.compile(r"^[0-9()+\-.\s]{7,20}$")


class FleetService:
    def __init__(self, shuttle_repo, driver_repo, assignment_repo, route_repo, timetable, audit):
        self.shuttle_repo = shuttle_repo
        self.driver_repo = driver_repo
        self.assignment_repo = assignment_repo
        self.route_repo = route_repo
        self.timetable = timetable
        self.audit = audit

    # ---------------------------------------------------------------- shuttles
    def list_shuttles(self):
        return self.shuttle_repo.find_all()

    def _shuttle_data(self, form, exclude_id=None):
        (Validator(form).string("vehicle_no", "Vehicle number", max_len=20, required=True)
         .integer("capacity", "Capacity", lo=1, hi=100, required=True).raise_if_invalid())
        vehicle_no = form["vehicle_no"].strip().upper()
        dup = self.shuttle_repo.find_by_vehicle_no(vehicle_no)
        if dup and dup.id != exclude_id:
            raise ValidationError("Vehicle number already exists.", fields={"vehicle_no": "Vehicle number already exists."})
        return {"vehicle_no": vehicle_no, "capacity": int(form["capacity"]), "in_service": bool(form.get("in_service"))}

    def create_shuttle(self, form, admin):
        s = self.shuttle_repo.create(self._shuttle_data(form))
        self.audit.log(admin, "CREATE", "SHUTTLE", s.id, {"vehicle_no": s.vehicle_no})
        return s

    def update_shuttle(self, shuttle_id, form, admin):
        if self.shuttle_repo.find_by_id(shuttle_id) is None:
            raise NotFoundError("Shuttle")
        s = self.shuttle_repo.update(shuttle_id, self._shuttle_data(form, shuttle_id))
        self.audit.log(admin, "UPDATE", "SHUTTLE", shuttle_id, {"in_service": s.in_service})
        return s

    # ---------------------------------------------------------------- drivers
    def list_drivers(self):
        return self.driver_repo.find_all()

    @staticmethod
    def _driver_data(form):
        v = (Validator(form).string("full_name", "Driver name", max_len=100, required=True)
             .string("phone", "Phone", max_len=20, required=True))
        if v.has("phone") and not PHONE_RE.match(form["phone"].strip()):
            v.fail("phone", "Enter a valid phone number.")
        v.raise_if_invalid()
        return {"full_name": form["full_name"].strip(), "phone": form["phone"].strip(), "is_active": bool(form.get("is_active"))}

    def create_driver(self, form, admin):
        d = self.driver_repo.create(self._driver_data(form))
        self.audit.log(admin, "CREATE", "DRIVER", d.id, {"name": d.full_name})
        return d

    def update_driver(self, driver_id, form, admin):
        if self.driver_repo.find_by_id(driver_id) is None:
            raise NotFoundError("Driver")
        d = self.driver_repo.update(driver_id, self._driver_data(form))
        self.audit.log(admin, "UPDATE", "DRIVER", driver_id, {"is_active": d.is_active})
        return d

    # ---------------------------------------------------------------- assignments
    def list_assignments(self, date_str=None):
        """FR-9.5: all assignments for a day (default today)."""
        return self.assignment_repo.find_by_date(date_str or self.timetable.today().date)

    def create_assignment(self, form, admin):
        v = (Validator(form).integer("route_id", "Route", lo=1, required=True)
             .integer("shuttle_id", "Shuttle", lo=1, required=True)
             .integer("driver_id", "Driver", lo=1, required=True)
             .date("service_date", "Date", required=True)
             .time("start_time", "Start time", required=True)
             .time("end_time", "End time", required=True))
        if "start_time" not in v.errors and "end_time" not in v.errors and v.has("start_time") and v.has("end_time") \
                and form["end_time"][:5] <= form["start_time"][:5]:
            v.fail("end_time", "End time must be after the start time.")                            # 3a
        v.raise_if_invalid()
        route = self.route_repo.find_by_id(int(form["route_id"]))
        shuttle = self.shuttle_repo.find_by_id(int(form["shuttle_id"]))
        driver = self.driver_repo.find_by_id(int(form["driver_id"]))
        if route is None:
            raise ValidationError("Route not found.", fields={"route_id": "Choose an existing route."})
        if shuttle is None:
            raise ValidationError("Shuttle not found.", fields={"shuttle_id": "Choose an existing shuttle."})
        if driver is None:
            raise ValidationError("Driver not found.", fields={"driver_id": "Choose an existing driver."})
        if not shuttle.in_service:                                                                   # FR-9.4
            raise ValidationError("This shuttle is out of service.", fields={"shuttle_id": "Shuttle is out of service."})
        if not driver.is_active:
            raise ValidationError("This driver is inactive.", fields={"driver_id": "Driver is inactive."})
        data = {"route_id": route.id, "shuttle_id": shuttle.id, "driver_id": driver.id, "service_date": form["service_date"],
                "start_time": form["start_time"][:5], "end_time": form["end_time"][:5]}
        conflicts = self.assignment_repo.find_conflicts(data["service_date"], data["start_time"], data["end_time"],
                                                        shuttle.id, driver.id)
        if conflicts:                                                                                # 4a
            c = conflicts[0]
            who = f"Shuttle {shuttle.vehicle_no}" if c.shuttle_id == shuttle.id else f"Driver {driver.full_name}"
            raise ConflictError(f"{who} is already assigned to Route {c.route_code} from {c.start_time} to {c.end_time}.",
                                details={"conflicting_assignment_id": c.id})
        a = self.assignment_repo.create(data, admin.id if admin else None)
        self.audit.log(admin, "CREATE", "ASSIGNMENT", a.id, data)
        return a

    def delete_assignment(self, assignment_id, admin):
        if self.assignment_repo.find_by_id(assignment_id) is None:
            raise NotFoundError("Assignment")
        self.assignment_repo.delete(assignment_id)
        self.audit.log(admin, "DELETE", "ASSIGNMENT", assignment_id)
