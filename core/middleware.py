from core.tenancy import activate_tenant, clear_current_tenant


class TenantMiddleware:
    """Covers session logins such as the Django admin; token requests are set by the auth class."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            user = getattr(request, 'user', None)
            if user is not None and user.is_authenticated:
                activate_tenant(user.tenant)
            return self.get_response(request)
        finally:
            clear_current_tenant()
