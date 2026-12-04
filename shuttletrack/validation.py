"""Server-side input validation (NFR-SE-4).

A Validator collects every field error and raises a single ValidationError so
the page can show each message next to its field (UI-6).
"""
import re
from datetime import date

from .errors import ValidationError

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Validator:
    def __init__(self, data=None):
        self.data = data or {}
        self.errors = {}

    # ---- helpers
    def value(self, field):
        v = self.data.get(field)
        return v.strip() if isinstance(v, str) else v

    def has(self, field):
        v = self.value(field)
        return v is not None and v != "" and v != []

    def fail(self, field, message):
        self.errors.setdefault(field, message)
        return self

    # ---- rules
    def required(self, field, label):
        if not self.has(field):
            self.fail(field, f"{label} is required.")
        return self

    def string(self, field, label, max_len=255, min_len=0, required=False):
        if not self.has(field):
            return self.required(field, label) if required else self
        v = str(self.value(field))
        if len(v) < min_len:
            self.fail(field, f"{label} must be at least {min_len} characters.")
        if len(v) > max_len:
            self.fail(field, f"{label} must be at most {max_len} characters.")
        return self

    def integer(self, field, label, lo=None, hi=None, required=False):
        if not self.has(field):
            return self.required(field, label) if required else self
        try:
            n = int(str(self.value(field)))
        except ValueError:
            return self.fail(field, f"{label} must be a whole number.")
        if (lo is not None and n < lo) or (hi is not None and n > hi):
            self.fail(field, f"{label} must be between {lo} and {hi}.")
        return self

    def number(self, field, label, lo=None, hi=None, required=False):
        if not self.has(field):
            return self.required(field, label) if required else self
        try:
            n = float(str(self.value(field)))
        except ValueError:
            return self.fail(field, f"{label} must be a number.")
        if (lo is not None and n < lo) or (hi is not None and n > hi):
            self.fail(field, f"{label} must be between {lo} and {hi}.")
        return self

    def time(self, field, label, required=False):
        if not self.has(field):
            return self.required(field, label) if required else self
        if not TIME_RE.match(str(self.value(field))[:5]):
            self.fail(field, f"{label} must be a time in HH:MM format.")
        return self

    def date(self, field, label, required=False):
        if not self.has(field):
            return self.required(field, label) if required else self
        v = str(self.value(field))
        try:
            if not DATE_RE.match(v):
                raise ValueError
            date.fromisoformat(v)
        except ValueError:
            self.fail(field, f"{label} must be a date (YYYY-MM-DD).")
        return self

    @property
    def ok(self):
        return not self.errors

    def raise_if_invalid(self, message="Please correct the highlighted fields."):
        if self.errors:
            raise ValidationError(message, fields=self.errors)
