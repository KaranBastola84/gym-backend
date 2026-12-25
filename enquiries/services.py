from django.db import transaction

from core.exceptions import DomainError
from core.tenancy import require_tenant

from .models import Enquiry, EnquiryFollowUp

ENQUIRY_FIELDS = (
    "name",
    "phone",
    "email",
    "source",
    "interest",
    "notes",
    "status",
    "follow_up_date",
)


def _clean_data(data):
    data = dict(data)
    if "name" in data:
        name = data["name"].strip()
        if len(name) < 2:
            raise DomainError("Enter the name.", code="enquiry_name")
        data["name"] = name
    if "phone" in data:
        data["phone"] = data["phone"].strip()
    return data


def create_enquiry(*, data, user):
    tenant = require_tenant(user)
    data = _clean_data(data)
    return Enquiry.all_objects.create(tenant=tenant, created_by=user, **data)


def update_enquiry(*, enquiry, data):
    data = _clean_data(data)
    for field in ENQUIRY_FIELDS:
        if field in data:
            setattr(enquiry, field, data[field])
    enquiry.save()
    return enquiry


def add_follow_up(*, enquiry, note, user, next_follow_up_date=None, status=None):
    tenant = require_tenant(user)
    note = note.strip()
    if len(note) < 2:
        raise DomainError("Enter a follow-up note.", code="follow_up_note")
    with transaction.atomic():
        enquiry = Enquiry.all_objects.select_for_update().get(pk=enquiry.pk, tenant=tenant)
        follow_up = EnquiryFollowUp.all_objects.create(
            tenant=tenant,
            enquiry=enquiry,
            note=note,
            next_follow_up_date=next_follow_up_date,
            created_by=user,
        )
        enquiry.follow_up_date = next_follow_up_date
        if status and status in Enquiry.Status.values:
            enquiry.status = status
        elif enquiry.status == Enquiry.Status.NEW:
            enquiry.status = Enquiry.Status.CONTACTED
        enquiry.save(update_fields=["follow_up_date", "status", "updated_at"])
    return enquiry, follow_up
