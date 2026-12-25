from django.db import transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token

from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from core.tenancy import get_current_tenant, require_tenant

from .models import LoginActivity, User


def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def record_login_activity(user, identifier, action, request):
    LoginActivity.objects.create(
        user=user,
        tenant=user.tenant if user else get_current_tenant(),
        identifier=(identifier or "")[:150],
        action=action,
        ip_address=client_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
    )


def login_user(*, user, request):
    """Return the user's token and record a successful login."""
    now = timezone.now()
    token, _ = Token.objects.get_or_create(user=user)
    user.last_login = now
    user.token_last_used_at = now
    user.save(update_fields=["last_login", "token_last_used_at"])
    record_login_activity(user, user.username, LoginActivity.Action.LOGIN, request)
    return token


def logout_user(*, user, request):
    Token.objects.filter(user=user).delete()
    record_login_activity(user, user.username, LoginActivity.Action.LOGOUT, request)


def change_password(*, user, new_password):
    """Change own password and replace the old token."""
    with transaction.atomic():
        user.set_password(new_password)
        user.token_last_used_at = timezone.now()
        user.save(update_fields=["password", "token_last_used_at"])
        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)
    return token


def update_profile(*, user, data):
    """Update the signed-in user's own profile fields."""
    for field, value in data.items():
        setattr(user, field, value)
    user.save()
    return user


def create_gym_admin(*, gym, data, actor):
    """Platform owner creates the first admin account of a gym."""
    data = dict(data)
    password = data.pop("password")
    with transaction.atomic():
        user = User.objects.create_user(password=password, role=User.Role.ADMIN, tenant=gym, **data)
        record_audit(
            actor=actor,
            tenant=gym,
            action=AuditLog.Action.CREATE,
            entity_type=AuditLog.Entity.STAFF,
            entity_id=user.id,
            summary=f"Created account {user.username}",
            new_values={"username": user.username, "role": user.role},
        )
    return user


def create_staff(*, data, actor):
    data = dict(data)
    password = data.pop("password")
    tenant = require_tenant(actor)
    with transaction.atomic():
        user = User.objects.create_user(password=password, tenant=tenant, **data)
        record_audit(
            actor=actor,
            action=AuditLog.Action.CREATE,
            entity_type=AuditLog.Entity.STAFF,
            entity_id=user.id,
            summary=f"Created account {user.username}",
            new_values={"username": user.username, "role": user.role},
        )
    return user


def check_admin_remains(user, *, new_is_active=None, new_role=None):
    """Block a change that leaves the gym with no active admin."""
    if (
        user.role != User.Role.ADMIN
        or not user.is_active
        or user.is_superuser
        or user.tenant_id is None
    ):
        return
    loses_admin = (new_is_active is False) or (
        new_role is not None and new_role != User.Role.ADMIN
    )
    if not loses_admin:
        return
    others = (
        User.objects.filter(
            tenant_id=user.tenant_id,
            role=User.Role.ADMIN,
            is_active=True,
            is_superuser=False,
        )
        .exclude(pk=user.pk)
        .exists()
    )
    if not others:
        raise DomainError(
            "This is the last active admin of the gym. Add another admin first.",
            code="last_admin_protected",
        )


def update_staff(*, user, data, actor):
    data = dict(data)
    if user == actor and data.get("is_active") is False:
        raise DomainError(
            "You cannot deactivate your own account.",
            code="self_deactivation_not_allowed",
            errors={"is_active": ["You cannot deactivate your own account."]},
        )
    check_admin_remains(
        user,
        new_is_active=data.get("is_active"),
        new_role=data.get("role"),
    )
    with transaction.atomic():
        for field, value in data.items():
            setattr(user, field, value)
        user.save()
        if user.is_active is False:
            Token.objects.filter(user=user).delete()
        record_audit(
            actor=actor,
            action=AuditLog.Action.UPDATE,
            entity_type=AuditLog.Entity.STAFF,
            entity_id=user.id,
            summary=f"Updated account {user.username}",
            new_values=data,
        )
    return user


def deactivate_staff(*, user, actor):
    if user == actor:
        raise DomainError(
            "You cannot deactivate your own account.",
            code="self_deactivation_not_allowed",
        )
    check_admin_remains(user)
    with transaction.atomic():
        user.is_active = False
        user.save(update_fields=["is_active"])
        Token.objects.filter(user=user).delete()
        record_audit(
            actor=actor,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.STAFF,
            entity_id=user.id,
            summary=f"Deactivated account {user.username}",
        )
    return user


def activate_staff(*, user, actor):
    user.is_active = True
    user.failed_login_attempts = 0
    user.locked_until = None
    user.save(update_fields=["is_active", "failed_login_attempts", "locked_until"])
    record_audit(
        actor=actor,
        action=AuditLog.Action.ACTIVATE,
        entity_type=AuditLog.Entity.STAFF,
        entity_id=user.id,
        summary=f"Activated account {user.username}",
    )
    return user


def reset_staff_password(*, user, new_password, actor):
    with transaction.atomic():
        user.set_password(new_password)
        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=["password", "failed_login_attempts", "locked_until"])
        Token.objects.filter(user=user).delete()
        record_audit(
            actor=actor,
            action=AuditLog.Action.RESET_PASSWORD,
            entity_type=AuditLog.Entity.STAFF,
            entity_id=user.id,
            summary=f"Reset password for {user.username}",
        )
    return user
