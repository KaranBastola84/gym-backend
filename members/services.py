from django.db import transaction
from django.utils import timezone

from core.exceptions import DomainError

from .models import Member


def _require_tenant(user):
    if user.tenant is None:
        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return user.tenant


def register_member(*, data, user):
    """Create a member and give it the next code for its gym."""
    tenant = _require_tenant(user)
    with transaction.atomic():
        member = Member.objects.create(tenant=tenant, created_by=user, **data)
        member.member_code = f'M-{member.pk:06d}'
        member.save(update_fields=['member_code', 'updated_at'])
    return member


def update_member(*, member, data):
    for field, value in data.items():
        setattr(member, field, value)
    member.save()
    return member


def archive_member(*, member):
    """Archive without deleting, so history stays intact (FR-10)."""
    if member.archived_at is None:
        member.archived_at = timezone.now()
        member.save(update_fields=['archived_at', 'updated_at'])
    return member
