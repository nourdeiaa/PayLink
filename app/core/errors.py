"""Domain errors. The API layer turns every DomainError into a JSON error response."""


class DomainError(Exception):
    status_code = 400
    code = "domain_error"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code


class NotFound(DomainError):
    status_code = 404
    code = "not_found"


class Conflict(DomainError):
    status_code = 409
    code = "conflict"


class ValidationFailed(DomainError):
    status_code = 422
    code = "validation_failed"


class Forbidden(DomainError):
    status_code = 403
    code = "forbidden"


class InsufficientFunds(DomainError):
    status_code = 409
    code = "insufficient_funds"


class InvalidTransition(DomainError):
    status_code = 409
    code = "invalid_transition"


class Rejection(DomainError):
    """A business rule (limit, velocity, blocked account) refuses a payment."""

    status_code = 422
    code = "payment_rejected"
