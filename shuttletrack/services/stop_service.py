"""StopService – administrator stop management (UC-10; FR-7.4, FR-7.5, BR-9)."""
from ..errors import ConflictError, NotFoundError, ValidationError
from ..validation import Validator


class StopService:
    def __init__(self, stop_repo, audit, network):
        self.stop_repo = stop_repo
        self.audit = audit
        self.network = network

    def list(self):
        codes = self.stop_repo.route_codes_by_stop()
        return [{"stop": s, "route_codes": codes.get(s.id, [])} for s in self.stop_repo.find_all()]

    def all(self):
        return self.stop_repo.find_all()

    def get(self, stop_id):
        stop = self.stop_repo.find_by_id(stop_id)
        if stop is None:
            raise NotFoundError("Stop")
        return stop

    def validate(self, form, exclude_id=None):
        v = (Validator(form).string("name", "Stop name", max_len=80, required=True)
             .string("description", "Description", max_len=255)
             .number("latitude", "Latitude", lo=-90, hi=90)
             .number("longitude", "Longitude", lo=-180, hi=180))
        if v.has("latitude") != v.has("longitude"):
            v.fail("longitude" if v.has("latitude") else "latitude", "Enter both latitude and longitude, or neither.")
        raw = form.get("landmark_tags") or ""
        tags = raw if isinstance(raw, list) else raw.split(",")
        tags = list(dict.fromkeys(t.strip() for t in tags if t and t.strip()))
        if any(len(t) > 40 for t in tags):
            v.fail("landmark_tags", "Each landmark tag must be at most 40 characters.")
        v.raise_if_invalid()
        dup = self.stop_repo.find_by_name(form["name"])
        if dup and dup.id != exclude_id:
            raise ValidationError("A stop with this name already exists.", fields={"name": "A stop with this name already exists."})
        return {"name": form["name"].strip(), "description": (form.get("description") or "").strip() or None,
                "latitude": float(form["latitude"]) if v.has("latitude") else None,
                "longitude": float(form["longitude"]) if v.has("longitude") else None,
                "landmark_tags": tags}

    def create(self, form, admin):
        stop = self.stop_repo.create(self.validate(form))
        self.network.changed()
        self.audit.log(admin, "CREATE", "STOP", stop.id, {"name": stop.name})
        return stop

    def update(self, stop_id, form, admin):
        self.get(stop_id)
        stop = self.stop_repo.update(stop_id, self.validate(form, exclude_id=stop_id))
        self.network.changed()
        self.audit.log(admin, "UPDATE", "STOP", stop_id, {"name": stop.name})
        return stop

    def routes_using(self, stop_id):
        return self.stop_repo.find_routes_using_stop(stop_id)

    def delete(self, stop_id, admin):
        """2b: refuse to delete a stop any route uses, listing those routes."""
        stop = self.get(stop_id)
        routes = self.stop_repo.find_routes_using_stop(stop_id)
        if routes:
            names = ", ".join(f"Route {r['code']}" for r in routes)
            raise ConflictError(f"“{stop.name}” is used by {names}. Remove it from those routes first.",
                                details={"routes": routes})
        self.stop_repo.delete(stop_id)
        self.network.changed()
        self.audit.log(admin, "DELETE", "STOP", stop_id, {"name": stop.name})
