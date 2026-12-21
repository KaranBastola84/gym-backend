import logging
import re
import time
import uuid

from core.request_context import (
    clear_request_actor,
    get_request_actor,
    reset_request_id,
    set_request_actor,
    set_request_id,
)
from core.tenancy import activate_tenant, clear_current_tenant

logger = logging.getLogger("gymcms.request")
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestIDMiddleware:
    """Give each request an ID, echo it in the response and log one JSON line."""

    header = "X-Request-ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get(self.header, "").strip()
        request_id = incoming if REQUEST_ID_PATTERN.fullmatch(incoming) else uuid.uuid4().hex
        token = set_request_id(request_id)
        started = time.monotonic()
        try:
            response = self.get_response(request)
            response[self.header] = request_id
            user_id, tenant_id = get_request_actor()
            logger.info(
                "request completed",
                extra={
                    "request_id": request_id,
                    "user_id": user_id,
                    "tenant_id": tenant_id,
                    "http_method": request.method,
                    "path": request.path,
                    "status_code": response.status_code,
                    "duration_ms": round((time.monotonic() - started) * 1000, 2),
                },
            )
            return response
        finally:
            clear_request_actor()
            reset_request_id(token)


class TenantMiddleware:
    """Covers session logins such as the Django admin; token requests are set by the auth class."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            user = getattr(request, "user", None)
            if user is not None and user.is_authenticated:
                activate_tenant(user.tenant)
                set_request_actor(user_id=user.pk, tenant_id=user.tenant_id)
            return self.get_response(request)
        finally:
            clear_current_tenant()
