from django.db import transaction
from django.utils import timezone

from core.tenancy import require_tenant

from . import selectors
from .models import Member


def register_member(*, data, user):
    """Create a member and give it the next code for its gym."""
    tenant = require_tenant(user)
    if data.get("waiver_signed"):
        data["waiver_signed_at"] = timezone.now()
    with transaction.atomic():
        member = Member.objects.create(tenant=tenant, created_by=user, **data)
        member.member_code = f"M-{member.pk:06d}"
        member.save(update_fields=["member_code", "updated_at"])
    return member


def duplicate_phone_warning(*, tenant, phone, exclude_member_id=None):
    matches = list(
        selectors.find_members_by_phone(
            tenant=tenant, phone=phone, exclude_member_id=exclude_member_id
        )
    )
    if not matches:
        return None
    return {
        "code": "duplicate_phone",
        "message": f"Phone {phone} is already used by {len(matches)} member(s).",
        "matches": matches,
    }


def update_member(*, member, data):
    for field, value in data.items():
        setattr(member, field, value)
    if member.waiver_signed and member.waiver_signed_at is None:
        member.waiver_signed_at = timezone.now()
    if not member.waiver_signed:
        member.waiver_signed_at = None
    member.save()
    return member


def archive_member(*, member):
    """Archive without deleting, so history stays intact (FR-10)."""
    if member.archived_at is None:
        member.archived_at = timezone.now()
        member.save(update_fields=["archived_at", "updated_at"])
    return member
