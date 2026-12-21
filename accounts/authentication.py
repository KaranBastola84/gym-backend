from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework import exceptions
from rest_framework.authentication import TokenAuthentication, get_authorization_header

from core.request_context import set_request_actor
from core.tenancy import activate_tenant

TOKEN_IDLE_TIMEOUT = timedelta(minutes=30)
# Write the last-used time at most once per minute to keep reads cheap.
TOKEN_TOUCH_INTERVAL = timedelta(minutes=1)


class ActiveTokenAuthentication(TokenAuthentication):
    """Reject tokens of deactivated users and tokens idle for 30 minutes."""

    def authenticate(self, request):
        """Accepts a raw key: Swagger sends 'Bearer <key>', clients may send 'Token <key>'."""
        parts = get_authorization_header(request).split()
        if not parts:
            return None
        if len(parts) == 1:
            key = parts[0]
        elif len(parts) == 2 and parts[0].lower() in (b"token", b"bearer"):
            key = parts[1]
        else:
            return None
        try:
            key = key.decode()
        except UnicodeError as exc:
            raise exceptions.AuthenticationFailed(_("Invalid token header.")) from exc
        user, token = self.authenticate_credentials(key)
        activate_tenant(user.tenant)
        set_request_actor(user_id=user.pk, tenant_id=user.tenant_id)
        return user, token

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if not user.is_active:
            raise exceptions.AuthenticationFailed("User inactive or deleted.")
        now = timezone.now()
        last_used = user.token_last_used_at
        if last_used is None or now - last_used > TOKEN_IDLE_TIMEOUT:
            token.delete()
            raise exceptions.AuthenticationFailed("Session expired. Log in again.")
        if now - last_used >= TOKEN_TOUCH_INTERVAL:
            type(user).objects.filter(pk=user.pk).update(token_last_used_at=now)
            user.token_last_used_at = now
        return user, token


class ActiveTokenScheme(OpenApiAuthenticationExtension):
    target_class = "accounts.authentication.ActiveTokenAuthentication"
    name = "tokenAuth"
    priority = 1

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer", "bearerFormat": "Token"}
