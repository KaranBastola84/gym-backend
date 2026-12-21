from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import SessionAuthentication

from core.request_context import set_request_actor
from core.tenancy import activate_tenant


class TenantSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            user = result[0]
            activate_tenant(user.tenant)
            set_request_actor(user_id=user.pk, tenant_id=user.tenant_id)
        return result


class TenantSessionScheme(OpenApiAuthenticationExtension):
    target_class = "core.authentication.TenantSessionAuthentication"
    name = "cookieAuth"
    priority = 1

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "cookie",
            "name": settings.SESSION_COOKIE_NAME,
        }
