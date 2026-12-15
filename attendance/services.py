from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core.exceptions import DomainError
from gym_settings.services import get_settings
from members.models import Member
from memberships.selectors import get_member_membership_status
from payments.selectors import get_member_balance

from .models import Attendance

ZERO = Decimal('0.00')


def _require_tenant(user):
    if user.tenant is None:
        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return user.tenant


def check_in_warnings(*, tenant, member, today):
    """Warnings shown at check-in (FR-26) and whether an override is needed."""
    settings = get_settings(tenant=tenant)
    membership, info = get_member_membership_status(
        member=member,
        today=today,
        expiring_days=settings.expiring_days,
        grace_days=settings.grace_days,
    )
    warnings = []
    needs_override = False
    if membership is None:
        warnings.append(
            {'code': 'no_membership', 'message': 'This member has no membership.'}
        )
        needs_override = True
    elif info['status'] == 'cancelled':
        warnings.append(
            {'code': 'membership_cancelled', 'message': 'Membership is cancelled.'}
        )
        needs_override = True
    elif info['status'] == 'expired':
        warnings.append(
            {
                'code': 'membership_expired',
                'message': f'Membership expired on {membership.expiry_date}.',
            }
        )
        if info['in_grace']:
            warnings.append(
                {
                    'code': 'grace_period',
                    'message': f"In grace period. {info['grace_days_left']} day(s) left.",
                }
            )
        else:
            needs_override = True
    balance = get_member_balance(member=member)
    if balance > ZERO:
        warnings.append(
            {'code': 'dues', 'message': f'Outstanding dues: {balance}.'}
        )
    return warnings, needs_override


def check_in_member(
    *, member, user, method=Attendance.Method.MANUAL, override_reason='', now=None
):
    """Check in once per day; a repeat scan returns the same visit (FR-25 to FR-27, FR-66)."""
    tenant = _require_tenant(user)
    now = now or timezone.now()
    today = timezone.localdate(now)
    with transaction.atomic():
        member = Member.all_objects.select_for_update().get(pk=member.pk, tenant=tenant)
        if member.archived_at is not None:
            raise DomainError(
                'An archived member cannot check in.', code='member_archived'
            )
        warnings, needs_override = check_in_warnings(
            tenant=tenant, member=member, today=today
        )
        existing = Attendance.all_objects.filter(
            tenant=tenant, member=member, date=today
        ).first()
        if existing is not None:
            return existing, False, warnings
        override_reason = (override_reason or '').strip()
        if needs_override and not override_reason:
            raise DomainError(
                'A recorded override reason is required to check in this member.',
                code='override_reason_required',
                errors={'override_reason': ['This field is required.']},
            )
        attendance = Attendance.all_objects.create(
            tenant=tenant,
            member=member,
            date=today,
            check_in_at=now,
            method=method,
            recorded_by=user,
            override_reason=override_reason,
        )
    return attendance, True, warnings


def check_out_member(*, attendance, user, now=None):
    """Set the check-out time once (FR-27)."""
    tenant = _require_tenant(user)
    with transaction.atomic():
        attendance = Attendance.all_objects.select_for_update().get(
            pk=attendance.pk, tenant=tenant
        )
        if attendance.check_out_at is None:
            attendance.check_out_at = now or timezone.now()
            attendance.save(update_fields=['check_out_at', 'updated_at'])
    return attendance
