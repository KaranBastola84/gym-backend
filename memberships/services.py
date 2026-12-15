from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from gym_settings.services import get_settings
from members.models import Member
from payments.models import Invoice
from payments.selectors import get_member_balance, get_membership_invoice
from payments.services import create_membership_invoice

from .models import Membership

ZERO = Decimal('0.00')


def _require_tenant(user):
    if user.tenant is None:
        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return user.tenant


def _lock_member(*, tenant, member):
    locked = Member.all_objects.select_for_update().get(pk=member.pk, tenant=tenant)
    if locked.archived_at is not None:
        raise DomainError(
            'An archived member cannot get a membership.', code='member_archived'
        )
    return locked


def _require_plan(*, tenant, plan):
    if plan.tenant_id != tenant.id or not plan.is_active:
        raise DomainError('This plan is not active.', code='plan_inactive')
    return plan


def _lock_membership(*, tenant, membership):
    return Membership.all_objects.select_for_update().get(pk=membership.pk, tenant=tenant)


def assign_membership(*, member, plan, user, start_date=None):
    """Assign a plan to a member and create its invoice (FR-14, FR-18)."""
    tenant = _require_tenant(user)
    with transaction.atomic():
        member = _lock_member(tenant=tenant, member=member)
        plan = _require_plan(tenant=tenant, plan=plan)
        start_date = start_date or timezone.localdate()
        has_current = Membership.all_objects.filter(
            tenant=tenant,
            member=member,
            status=Membership.Status.ACTIVE,
            expiry_date__gte=start_date,
        ).exists()
        if has_current:
            raise DomainError(
                'This member already has an active membership.',
                code='active_membership_exists',
            )
        expiry_date = start_date + timedelta(days=plan.duration_days - 1)
        membership = Membership.all_objects.create(
            tenant=tenant,
            member=member,
            plan=plan,
            start_date=start_date,
            expiry_date=expiry_date,
            created_by=user,
        )
        invoice = create_membership_invoice(
            member=member,
            membership=membership,
            plan=plan,
            invoice_type=Invoice.Type.NEW,
            user=user,
        )
        record_audit(
            actor=user,
            action=AuditLog.Action.ASSIGN,
            entity_type=AuditLog.Entity.MEMBERSHIP,
            entity_id=membership.id,
            summary=f'Assigned {plan.name} to {member.member_code}',
            new_values={
                'member': member.member_code,
                'plan': plan.name,
                'start_date': str(start_date),
                'expiry_date': str(expiry_date),
                'invoice': invoice.number,
            },
        )
    return membership


def renew_membership(*, membership, plan, user):
    """Renew after the old expiry; starts on the payment date when late (FR-15, rule 3, 6)."""
    tenant = _require_tenant(user)
    with transaction.atomic():
        membership = _lock_membership(tenant=tenant, membership=membership)
        if membership.status == Membership.Status.CANCELLED:
            raise DomainError(
                'A cancelled membership cannot be renewed.', code='membership_cancelled'
            )
        member = _lock_member(tenant=tenant, member=membership.member)
        plan = _require_plan(tenant=tenant, plan=plan)
        today = timezone.localdate()
        grace_days = get_settings(tenant=tenant).grace_days
        if today <= membership.expiry_date + timedelta(days=grace_days):
            new_start = membership.expiry_date + timedelta(days=1)
        else:
            new_start = today
        has_overlap = (
            Membership.all_objects.filter(
                tenant=tenant,
                member=member,
                status=Membership.Status.ACTIVE,
                expiry_date__gte=new_start,
            )
            .exclude(pk=membership.pk)
            .exists()
        )
        if has_overlap:
            raise DomainError(
                'This member already has a membership for that period.',
                code='membership_overlap',
            )
        new_expiry = new_start + timedelta(days=plan.duration_days - 1)
        new_membership = Membership.all_objects.create(
            tenant=tenant,
            member=member,
            plan=plan,
            start_date=new_start,
            expiry_date=new_expiry,
            created_by=user,
        )
        invoice = create_membership_invoice(
            member=member,
            membership=new_membership,
            plan=plan,
            invoice_type=Invoice.Type.RENEWAL,
            user=user,
        )
        record_audit(
            actor=user,
            action=AuditLog.Action.RENEW,
            entity_type=AuditLog.Entity.MEMBERSHIP,
            entity_id=new_membership.id,
            summary=f'Renewed {member.member_code} with {plan.name}',
            old_values={
                'membership': membership.id,
                'expiry_date': str(membership.expiry_date),
            },
            new_values={
                'membership': new_membership.id,
                'plan': plan.name,
                'start_date': str(new_start),
                'expiry_date': str(new_expiry),
                'invoice': invoice.number,
            },
        )
    return new_membership


def _unused_days_credit(*, membership, invoice, today):
    """Value of unused days on the old plan, based on the amount paid (rule: upgrade)."""
    if invoice is None:
        return ZERO
    paid = min(invoice.amount_paid, invoice.total)
    if paid <= 0:
        return ZERO
    total_days = (membership.expiry_date - membership.start_date).days + 1
    remaining_days = max((membership.expiry_date - today).days + 1, 0)
    if remaining_days == 0:
        return ZERO
    return (paid * remaining_days / total_days).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )


def upgrade_membership(*, membership, plan, user):
    """Switch to a new plan now; unused value is credited and old dues remain (FR-15, rule)."""
    tenant = _require_tenant(user)
    with transaction.atomic():
        membership = _lock_membership(tenant=tenant, membership=membership)
        if membership.status == Membership.Status.CANCELLED:
            raise DomainError(
                'A cancelled membership cannot be upgraded.',
                code='membership_cancelled',
            )
        if plan.pk == membership.plan_id:
            raise DomainError(
                'Choose a different plan to upgrade.', code='same_plan'
            )
        member = _lock_member(tenant=tenant, member=membership.member)
        plan = _require_plan(tenant=tenant, plan=plan)
        today = timezone.localdate()
        old_invoice = get_membership_invoice(membership=membership)
        credit = _unused_days_credit(
            membership=membership, invoice=old_invoice, today=today
        )

        membership.status = Membership.Status.CANCELLED
        membership.cancelled_at = timezone.now()
        membership.cancel_reason = f'Upgraded to {plan.name}'
        membership.save(
            update_fields=['status', 'cancelled_at', 'cancel_reason', 'updated_at']
        )

        new_expiry = today + timedelta(days=plan.duration_days - 1)
        new_membership = Membership.all_objects.create(
            tenant=tenant,
            member=member,
            plan=plan,
            start_date=today,
            expiry_date=new_expiry,
            created_by=user,
        )
        invoice = create_membership_invoice(
            member=member,
            membership=new_membership,
            plan=plan,
            invoice_type=Invoice.Type.UPGRADE,
            user=user,
            credit_amount=credit,
        )
        record_audit(
            actor=user,
            action=AuditLog.Action.UPGRADE,
            entity_type=AuditLog.Entity.MEMBERSHIP,
            entity_id=new_membership.id,
            summary=f'Upgraded {member.member_code} to {plan.name}',
            old_values={
                'membership': membership.id,
                'plan': membership.plan.name,
                'expiry_date': str(membership.expiry_date),
            },
            new_values={
                'membership': new_membership.id,
                'plan': plan.name,
                'expiry_date': str(new_expiry),
                'credit_amount': str(credit),
                'invoice': invoice.number,
            },
        )
    return new_membership


def cancel_membership(*, membership, reason, user):
    """Cancel a membership. No automatic refund; dues stay payable (FR-15, rules)."""
    tenant = _require_tenant(user)
    reason = (reason or '').strip()
    if not reason:
        raise DomainError('A cancellation reason is required.', code='reason_required')
    with transaction.atomic():
        membership = _lock_membership(tenant=tenant, membership=membership)
        if membership.status == Membership.Status.CANCELLED:
            raise DomainError(
                'This membership is already cancelled.',
                code='membership_cancelled',
            )
        membership.status = Membership.Status.CANCELLED
        membership.cancelled_at = timezone.now()
        membership.cancel_reason = reason
        membership.save(
            update_fields=['status', 'cancelled_at', 'cancel_reason', 'updated_at']
        )
        record_audit(
            actor=user,
            action=AuditLog.Action.CANCEL,
            entity_type=AuditLog.Entity.MEMBERSHIP,
            entity_id=membership.id,
            summary=f'Cancelled membership of {membership.member.member_code}',
            old_values={'status': Membership.Status.ACTIVE},
            new_values={'status': Membership.Status.CANCELLED, 'reason': reason},
        )
    return membership


def member_dues_total(*, member):
    return get_member_balance(member=member)
