from contextvars import ContextVar

_request_id = ContextVar("request_id", default=None)
_user_id = ContextVar("user_id", default=None)
_tenant_id = ContextVar("tenant_id", default=None)


def get_request_id():
    return _request_id.get()


def set_request_id(value):
    return _request_id.set(value)


def reset_request_id(token):
    _request_id.reset(token)


def set_request_actor(*, user_id=None, tenant_id=None):
    _user_id.set(user_id)
    _tenant_id.set(tenant_id)


def get_request_actor():
    """Return (user id, tenant id) of the acting user for the current request."""
    return _user_id.get(), _tenant_id.get()


def clear_request_actor():
    _user_id.set(None)
    _tenant_id.set(None)
