from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Membership

STATUS_CHOICES = ('all', 'active', 'expiring', 'expired', 'in_grace', 'cancelled')


def effective_status(membership, *, today, expiring_days, grace_days):
    """The status a member sees: active, expiring, expired (with grace info) or cancelled."""
    if membership.status == Membership.Status.CANCELLED:
        return {'status': 'cancelled', 'in_grace': False, 'grace_days_left': 0}
    if membership.expiry_date < today:
        days_over = (today - membership.expiry_date).days
        in_grace = days_over <= grace_days
        return {
            'status': 'expired',
            'in_grace': in_grace,
            'grace_days_left': max(grace_days - days_over, 0) if in_grace else 0,
        }
    if membership.expiry_date <= today + timedelta(days=expiring_days):
        return {'status': 'expiring', 'in_grace': False, 'grace_days_left': 0}
    return {'status': 'active', 'in_grace': False, 'grace_days_left': 0}


def list_memberships(
    *,
    tenant,
    status='all',
    member_id=None,
    search=None,
    today=None,
    expiring_days=0,
    grace_days=0,
):
    today = today or timezone.localdate()
    queryset = Membership.all_objects.filter(tenant=tenant).select_related(
        'member', 'plan'
    )
    if member_id:
        queryset = queryset.filter(member_id=member_id)
    if search:
        text = search.strip()
        queryset = queryset.filter(
            Q(member__full_name__icontains=text)
            | Q(member__phone__icontains=text)
            | Q(member__member_code__icontains=text)
        )

    if status == 'cancelled':
        queryset = queryset.filter(status=Membership.Status.CANCELLED)
    elif status == 'expired':
        queryset = queryset.filter(
            status=Membership.Status.ACTIVE, expiry_date__lt=today
        )
    elif status == 'in_grace':
        grace_start = today - timedelta(days=grace_days)
        queryset = queryset.filter(
            status=Membership.Status.ACTIVE,
            expiry_date__lt=today,
            expiry_date__gte=grace_start,
        )
    elif status == 'expiring':
        queryset = queryset.filter(
            status=Membership.Status.ACTIVE,
            expiry_date__gte=today,
            expiry_date__lte=today + timedelta(days=expiring_days),
        )
    elif status == 'active':
        queryset = queryset.filter(
            status=Membership.Status.ACTIVE,
            expiry_date__gt=today + timedelta(days=expiring_days),
        )
    return queryset.order_by('-start_date', '-id')


def list_expiring(*, tenant, days, today=None):
    """Memberships that expire in the next days (FR-38)."""
    today = today or timezone.localdate()
    return (
        Membership.all_objects.filter(
            tenant=tenant,
            status=Membership.Status.ACTIVE,
            expiry_date__gte=today,
            expiry_date__lte=today + timedelta(days=days),
        )
        .select_related('member', 'plan')
        .order_by('expiry_date', 'id')
    )


def count_active_members(*, tenant, today=None):
    today = today or timezone.localdate()
    return (
        Membership.all_objects.filter(
            tenant=tenant,
            status=Membership.Status.ACTIVE,
            expiry_date__gte=today,
        )
        .values('member_id')
        .distinct()
        .count()
    )


def get_current_membership(*, member, today=None):
    """The membership that covers today, if any."""
    today = today or timezone.localdate()
    return (
        Membership.all_objects.filter(
            tenant=member.tenant,
            member=member,
            status=Membership.Status.ACTIVE,
            start_date__lte=today,
            expiry_date__gte=today,
        )
        .select_related('plan')
        .order_by('-start_date', '-id')
        .first()
    )


def get_latest_membership(*, member):
    return (
        Membership.all_objects.filter(tenant=member.tenant, member=member)
        .select_related('plan')
        .order_by('-start_date', '-id')
        .first()
    )


def list_member_memberships(*, member):
    return (
        Membership.all_objects.filter(tenant=member.tenant, member=member)
        .select_related('plan')
        .order_by('-start_date', '-id')
    )


def get_member_membership_status(*, member, today=None, expiring_days=0, grace_days=0):
    """Status of the member's current or latest membership (for check-in warnings)."""
    today = today or timezone.localdate()
    membership = get_current_membership(member=member, today=today)
    if membership is None:
        membership = get_latest_membership(member=member)
    if membership is None:
        return None, None
    return membership, effective_status(
        membership, today=today, expiring_days=expiring_days, grace_days=grace_days
    )
