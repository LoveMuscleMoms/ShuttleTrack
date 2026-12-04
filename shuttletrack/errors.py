"""Application error hierarchy (SDD §1.6).

Services raise these; the web layer turns them into an HTTP status plus a
plain-language message (and per-field messages shown next to inputs, UI-6).
"""


class AppError(Exception):
    status = 500
    code = "INTERNAL_ERROR"

    def __init__(self, message, fields=None, details=None):
        super().__init__(message)
        self.message = message
        self.fields = fields or {}
        self.details = details or {}

    def to_dict(self):
        return {"error": {"code": self.code, "message": self.message,
                          "fields": self.fields, "details": self.details}}


class ValidationError(AppError):
    status, code = 400, "VALIDATION_ERROR"


class AuthenticationError(AppError):
    status, code = 401, "UNAUTHENTICATED"


class ForbiddenError(AppError):
    status, code = 403, "FORBIDDEN"

    def __init__(self, message="You do not have permission to do that.", **kw):
        super().__init__(message, **kw)


class NotFoundError(AppError):
    status, code = 404, "NOT_FOUND"

    def __init__(self, what="Resource"):
        super().__init__(f"{what} not found.")


class ConflictError(AppError):
    status, code = 409, "CONFLICT"


class AccountLockedError(AppError):
    status, code = 423, "ACCOUNT_LOCKED"
