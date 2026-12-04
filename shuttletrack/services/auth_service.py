"""AuthService – registration and log-in (UC-01, UC-02; FR-1.1 – FR-1.6)."""
import math
import re
from datetime import timedelta

from ..errors import AccountLockedError, AuthenticationError, ConflictError, ValidationError
from ..models import User
from ..validation import Validator

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class AuthService:
    def __init__(self, user_repo, hasher, audit, clock, config):
        self.user_repo = user_repo
        self.hasher = hasher
        self.audit = audit
        self.clock = clock
        self.config = config

    @staticmethod
    def password_problem(pw):
        if not isinstance(pw, str) or len(pw) < 8:
            return "Password must be at least 8 characters."
        if not re.search(r"[A-Za-z]", pw):
            return "Password must contain at least one letter."
        if not re.search(r"\d", pw):
            return "Password must contain at least one digit."
        return None

    def is_university_email(self, email):
        domain = email.lower().rsplit("@", 1)[-1] if "@" in email else ""
        return domain in self.config["ALLOWED_EMAIL_DOMAINS"]

    def register(self, form):
        """UC-01. Creates STUDENT accounts only – administrators come from the seed script (BR-2)."""
        v = (Validator(form).string("full_name", "Full name", max_len=100, min_len=2, required=True)
             .string("email", "E-mail", max_len=254, required=True)
             .required("password", "Password").required("confirm_password", "Password confirmation"))
        email = (form.get("email") or "").strip()
        if email and not EMAIL_RE.match(email):
            v.fail("email", "Enter a valid e-mail address.")
        elif email and not self.is_university_email(email):
            v.fail("email", "Please use your university e-mail address.")                 # 4a
        password = form.get("password") or ""
        if password:
            problem = self.password_problem(password)
            if problem:
                v.fail("password", problem)                                                  # 4c
            elif form.get("confirm_password") and password != form.get("confirm_password"):
                v.fail("confirm_password", "Passwords do not match.")
        v.raise_if_invalid()
        if self.user_repo.find_by_email(email):
            raise ConflictError("An account already exists for this e-mail.", fields={"email": "An account already exists for this e-mail."})  # 4b
        return self.user_repo.create(form["full_name"].strip(), email, self.hasher.hash(password), User.ROLE_STUDENT, self.clock.now())

    def login(self, email, password):
        """UC-02. Returns the authenticated User."""
        fields = {}
        if not email:
            fields["email"] = "E-mail is required."
        if not password:
            fields["password"] = "Password is required."
        if fields:
            raise ValidationError("E-mail and password are required.", fields=fields)
        now = self.clock.now()
        user = self.user_repo.find_by_email(email)
        if user and user.is_locked(now):                                                     # 2a
            raise self._locked(user, now)
        if not user or not user.is_active or not self.hasher.verify(password, user.password_hash):
            if user:
                lock_until = now + timedelta(minutes=self.config["LOCK_MINUTES"])
                updated = self.user_repo.record_failed_login(user.id, self.config["MAX_FAILED_ATTEMPTS"], lock_until)
                if updated.is_locked(now):                                                   # 4b
                    raise self._locked(updated, now)
            raise AuthenticationError("Invalid e-mail or password.")                         # 4a – does not reveal which
        self.user_repo.record_successful_login(user.id, now)
        self.audit.usage(user, "LOGIN")
        return user

    @staticmethod
    def _locked(user, now):
        minutes = max(1, math.ceil((user.locked_until - now).total_seconds() / 60))
        return AccountLockedError(f"Too many failed attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
                                  details={"minutes_remaining": minutes})

    def get_user(self, user_id):
        user = self.user_repo.find_by_id(user_id)
        return user if user and user.is_active else None
