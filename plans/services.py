from core.exceptions import DomainError

from .models import Plan


def _require_tenant(user):
    if user.tenant is None:
        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return user.tenant


def create_plan(*, data, user):
    tenant = _require_tenant(user)
    return Plan.objects.create(tenant=tenant, created_by=user, **data)


def update_plan(*, plan, data):
    for field, value in data.items():
        setattr(plan, field, value)
    plan.save()
    return plan


def deactivate_plan(*, plan):
    """Hide the plan from new memberships. Old memberships keep it (FR-13)."""
    if plan.is_active:
        plan.is_active = False
        plan.save(update_fields=['is_active', 'updated_at'])
    return plan
