import logging

from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("gymcms.error")


class DomainError(Exception):
    """A broken business rule, as opposed to malformed input."""

    status_code = 400
    code = "domain_error"

    def __init__(self, message, code=None, errors=None, status_code=None):
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.errors = errors or {}
        if status_code is not None:
            self.status_code = status_code


_STATUS_CODES = {
    400: "validation_error",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    429: "throttled",
}


def _envelope(code, message, errors, status_code):
    return Response({"code": code, "message": message, "errors": errors}, status=status_code)


def _unexpected_error_response(exc):
    logger.error("Unhandled server error", exc_info=exc)
    return _envelope(
        "server_error",
        "Something went wrong on the server. Try again.",
        {},
        500,
    )


def envelope_exception_handler(exc, context):
    """One error format for the whole API: code, message, errors."""
    if isinstance(exc, DomainError):
        return _envelope(exc.code, exc.message, exc.errors, exc.status_code)

    response = drf_exception_handler(exc, context)
    if response is None:
        return _unexpected_error_response(exc)

    detail = response.data
    code = _STATUS_CODES.get(response.status_code, "error")
    errors = {}

    if isinstance(detail, dict):
        errors = {
            field: value if isinstance(value, list) else [value] for field, value in detail.items()
        }
        first = next(iter(errors.values()))[0]
        single_field_error = (
            len(errors) == 1
            and "non_field_errors" in errors
            and len(errors["non_field_errors"]) == 1
        )
        message = first if single_field_error else "Validation failed."
        if single_field_error:
            code = getattr(first, "code", code)
    elif isinstance(detail, list):
        errors = {"non_field_errors": detail}
        message = detail[0] if len(detail) == 1 else "Validation failed."
        if len(detail) == 1:
            code = getattr(detail[0], "code", code)
    else:
        message = str(detail)
        code = getattr(detail, "code", code)

    return _envelope(code, message, errors, response.status_code)
