"""Errors the services raise; main.py maps them to HTTP status codes."""


class AppError(Exception):
    status_code = 400

    def __init__(self, detail: str, **extra: object) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = extra  # further fields for the response body


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class RuleViolation(AppError):
    """The request is well-formed but breaks a business rule."""

    status_code = 422


class ServiceUnavailable(AppError):
    status_code = 503
