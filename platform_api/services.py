from django.db import transaction
from rest_framework.authtoken.models import Token

from accounts.services import create_gym_admin as create_tenant_admin
from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from core.models import Tenant


@transaction.atomic
def create_gym(*, data):
    """Create one gym (a tenant)."""
    return Tenant.objects.create(**data)


@transaction.atomic
def create_gym_admin(*, gym, data, actor):
    """Create an admin account inside one gym (FR-44)."""
    return create_tenant_admin(gym=gym, data=data, actor=actor)


def _require_gym_account(user):
    if user.is_superuser or user.tenant_id is None:
        raise DomainError(
            "Platform owner accounts are not managed here.",
            code="platform_account_protected",
        )


@transaction.atomic
def deactivate_gym_user(*, user, actor):
    """Platform owner deactivates a gym account and ends its sessions."""
    _require_gym_account(user)
    user.is_active = False
    user.save(update_fields=["is_active"])
    Token.objects.filter(user=user).delete()
    record_audit(
        actor=actor,
        tenant=user.tenant,
        action=AuditLog.Action.DEACTIVATE,
        entity_type=AuditLog.Entity.STAFF,
        entity_id=user.id,
        summary=f"Deactivated account {user.username}",
    )
    return user


@transaction.atomic
def activate_gym_user(*, user, actor):
    """Platform owner reactivates a gym account."""
    _require_gym_account(user)
    user.is_active = True
    user.failed_login_attempts = 0
    user.locked_until = None
    user.save(update_fields=["is_active", "failed_login_attempts", "locked_until"])
    record_audit(
        actor=actor,
        tenant=user.tenant,
        action=AuditLog.Action.ACTIVATE,
        entity_type=AuditLog.Entity.STAFF,
        entity_id=user.id,
        summary=f"Activated account {user.username}",
    )
    return user
