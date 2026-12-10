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
