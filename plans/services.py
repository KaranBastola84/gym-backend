from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError

from .models import Plan


def _require_tenant(user):
    if user.tenant is None:
        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return user.tenant


def _plan_values(plan):
    return {
        'name': plan.name,
        'duration_days': plan.duration_days,
        'price': str(plan.price),
        'admission_fee': str(plan.admission_fee),
        'is_active': plan.is_active,
    }


def create_plan(*, data, user):
    tenant = _require_tenant(user)
    plan = Plan.objects.create(tenant=tenant, created_by=user, **data)
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.PLAN,
        entity_id=plan.id,
        summary=f'Created plan {plan.name}',
        new_values=_plan_values(plan),
    )
    return plan


def update_plan(*, plan, data, user):
    old_values = _plan_values(plan)
    for field, value in data.items():
        setattr(plan, field, value)
    plan.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.PLAN,
        entity_id=plan.id,
        summary=f'Updated plan {plan.name}',
        old_values=old_values,
        new_values=_plan_values(plan),
    )
    return plan


def deactivate_plan(*, plan, user):
    """Hide the plan from new memberships. Old memberships keep it (FR-13)."""
    if plan.is_active:
        old_values = _plan_values(plan)
        plan.is_active = False
        plan.save(update_fields=['is_active', 'updated_at'])
        record_audit(
            actor=user,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.PLAN,
            entity_id=plan.id,
            summary=f'Deactivated plan {plan.name}',
            old_values=old_values,
            new_values=_plan_values(plan),
        )
    return plan
