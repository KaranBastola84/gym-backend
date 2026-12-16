from contextvars import ContextVar

_current_tenant = ContextVar('current_tenant', default=None)


class TenantNotSet(RuntimeError):
    pass


def get_current_tenant():
    return _current_tenant.get()


def activate_tenant(tenant):
    return _current_tenant.set(tenant)


def clear_current_tenant():
    _current_tenant.set(None)


def require_tenant(user):
    """Return the user's gym, or fail with the standard tenant_not_set error."""
    tenant = getattr(user, 'tenant', None)
    if tenant is None:
        from core.exceptions import DomainError

        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return tenant
