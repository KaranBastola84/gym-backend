from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from core.tenancy import require_tenant

from .models import Plan


def _plan_values(plan):
    return {
        "name": plan.name,
        "duration_days": plan.duration_days,
        "price": str(plan.price),
        "admission_fee": str(plan.admission_fee),
        "is_active": plan.is_active,
    }


def create_plan(*, data, user):
    tenant = require_tenant(user)
    plan = Plan.objects.create(tenant=tenant, created_by=user, **data)
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.PLAN,
        entity_id=plan.id,
        summary=f"Created plan {plan.name}",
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
        summary=f"Updated plan {plan.name}",
        old_values=old_values,
        new_values=_plan_values(plan),
    )
    return plan


def deactivate_plan(*, plan, user):
    """Hide the plan from new memberships. Old memberships keep it (FR-13)."""
    if plan.is_active:
        old_values = _plan_values(plan)
        plan.is_active = False
        plan.save(update_fields=["is_active", "updated_at"])
        record_audit(
            actor=user,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.PLAN,
            entity_id=plan.id,
            summary=f"Deactivated plan {plan.name}",
            old_values=old_values,
            new_values=_plan_values(plan),
        )
    return plan


def _validate_offer_data(*, tenant, data, exclude_id=None):
    from .models import Offer

    if data["start_date"] > data["end_date"]:
        raise DomainError("Offer end date must be on or after the start date.", code="offer_dates")
    if data.get("discount_type") == Offer.DiscountType.PERCENT and data.get("value", 0) > 100:
        raise DomainError("Percent off cannot be more than 100.", code="offer_percent")
    if data["is_active"]:
        overlapping = Offer.all_objects.filter(
            tenant=tenant,
            plan_id=data["plan"].pk,
            is_active=True,
            start_date__lte=data["end_date"],
            end_date__gte=data["start_date"],
        )
        if exclude_id is not None:
            overlapping = overlapping.exclude(pk=exclude_id)
        if overlapping.exists():
            raise DomainError(
                "Another active offer overlaps these dates on this plan.",
                code="offer_overlap",
            )


def create_offer(*, data, user):
    from audit.models import AuditLog
    from audit.services import record_audit

    from .models import Offer


    tenant = require_tenant(user)
    data = dict(data)
    data.setdefault("is_active", True)
    data.setdefault("discount_type", Offer.DiscountType.FIXED_PRICE)
    data.setdefault("value", 0)
    data.setdefault("free_admission", False)
    data.setdefault("bonus_days", 0)
    plan = data["plan"]
    if plan.tenant_id != tenant.id or not plan.is_active:
        raise DomainError("Choose an active plan of your gym.", code="plan_inactive")
    _validate_offer_data(tenant=tenant, data=data)
    offer = Offer.all_objects.create(tenant=tenant, created_by=user, **data)
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.PLAN,
        entity_id=offer.id,
        summary=f"Created offer {offer.occasion_name} on {plan.name}",
        new_values={
            "plan": plan.name,
            "occasion_name": offer.occasion_name,
            "discount_type": offer.discount_type,
            "value": str(offer.value),
            "start_date": str(offer.start_date),
            "end_date": str(offer.end_date),
        },
    )
    return offer


def update_offer(*, offer, data, user):
    from audit.models import AuditLog
    from audit.services import record_audit

    old_values = {
        "occasion_name": offer.occasion_name,
        "start_date": str(offer.start_date),
        "end_date": str(offer.end_date),
        "is_active": offer.is_active,
        "discount_type": offer.discount_type,
        "value": str(offer.value),
    }
    for field in (
        "occasion_name",
        "start_date",
        "end_date",
        "is_active",
        "discount_type",
        "value",
        "free_admission",
        "bonus_days",
    ):
        if field in data:
            setattr(offer, field, data[field])
    if "plan" in data and data["plan"] is not None:
        if data["plan"].tenant_id != offer.tenant_id or not data["plan"].is_active:
            raise DomainError("Choose an active plan of your gym.", code="plan_inactive")
        offer.plan = data["plan"]
    offer.occasion_name = offer.occasion_name.strip()
    if len(offer.occasion_name) < 2:
        raise DomainError("Enter the occasion name.", code="offer_name")
    _validate_offer_data(
        tenant=offer.tenant,
        data={
            "plan": offer.plan,
            "start_date": offer.start_date,
            "end_date": offer.end_date,
            "is_active": offer.is_active,
            "discount_type": offer.discount_type,
            "value": offer.value,
        },
        exclude_id=offer.pk,
    )
    offer.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.PLAN,
        entity_id=offer.id,
        summary=f"Updated offer {offer.occasion_name} on {offer.plan.name}",
        old_values=old_values,
        new_values={
            "occasion_name": offer.occasion_name,
            "start_date": str(offer.start_date),
            "end_date": str(offer.end_date),
            "is_active": offer.is_active,
            "discount_type": offer.discount_type,
            "value": str(offer.value),
        },
    )
    return offer


def deactivate_offer(*, offer, user):
    from audit.models import AuditLog
    from audit.services import record_audit

    if offer.is_active:
        offer.is_active = False
        offer.save(update_fields=["is_active", "updated_at"])
        record_audit(
            actor=user,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.PLAN,
            entity_id=offer.id,
            summary=f"Deactivated offer {offer.occasion_name}",
            old_values={"is_active": True},
            new_values={"is_active": False},
        )
    return offer
