from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError

from .models import LandingPage, LandingPhoto, LandingReview, LandingSection

PAGE_FIELDS = (
    "headline",
    "subheadline",
    "about",
    "opening_hours",
    "location",
    "address",
    "contact_phone",
    "contact_email",
    "show_stats",
    "is_published",
)


def get_or_create_page(*, tenant):
    page, _ = LandingPage.objects.get_or_create(
        tenant=tenant,
        defaults={"headline": tenant.name},
    )
    return page


def update_page(*, tenant, data, user):
    page = get_or_create_page(tenant=tenant)
    old_values = {field: str(getattr(page, field)) for field in data if field in PAGE_FIELDS}
    for field in PAGE_FIELDS:
        if field in data:
            setattr(page, field, data[field])
    page.updated_by = user
    page.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE_SETTINGS,
        entity_type=AuditLog.Entity.SETTINGS,
        entity_id=page.pk,
        summary="Updated landing page",
        old_values=old_values,
        new_values={field: str(getattr(page, field)) for field in data if field in PAGE_FIELDS},
    )
    return page


def create_section(*, tenant, data):
    section = LandingSection.all_objects.create(tenant=tenant, **data)
    return section


def update_section(*, section, data):
    for field in ("title", "body", "sort_order", "is_visible"):
        if field in data:
            setattr(section, field, data[field])
    section.save()
    return section


def delete_section(*, section):
    section.delete()


def create_photo(*, tenant, data):
    return LandingPhoto.all_objects.create(tenant=tenant, **data)


def update_photo(*, photo, data):
    for field in ("caption", "sort_order", "is_visible", "image"):
        if field in data:
            setattr(photo, field, data[field])
    photo.save()
    return photo


def delete_photo(*, photo):
    photo.delete()


def create_review(*, tenant, data):
    data = dict(data)
    if data.get("is_published") and not data.get("consent_given", False):
        raise DomainError(
            "A review needs the reviewer's permission before it can be published.",
            code="review_consent",
        )
    return LandingReview.all_objects.create(tenant=tenant, **data)


def update_review(*, review, data):
    data = dict(data)
    consent = data.get("consent_given", review.consent_given)
    published = data.get("is_published", review.is_published)
    if published and not consent:
        raise DomainError(
            "A review needs the reviewer's permission before it can be published.",
            code="review_consent",
        )
    for field in (
        "reviewer_name",
        "reviewer_role",
        "rating",
        "review_text",
        "consent_given",
        "is_published",
    ):
        if field in data:
            setattr(review, field, data[field])
    review.save()
    return review


def delete_review(*, review):
    review.delete()


def submit_public_enquiry(*, tenant, data, honeypot=""):
    """Public enquiry form with spam protection (FR-83)."""
    if honeypot.strip():
        raise DomainError("Could not send the enquiry.", code="spam_detected")
    page = LandingPage.objects.filter(tenant=tenant, is_published=True).first()
    if page is None:
        raise DomainError(
            "This gym page is not published.", code="landing_not_published", status_code=404
        )
    from enquiries.models import Enquiry

    name = data["name"].strip()
    phone = data["phone"].strip()
    if len(name) < 2 or len(phone) < 7:
        raise DomainError("Enter your name and phone number.", code="enquiry_invalid")
    return Enquiry.all_objects.create(
        tenant=tenant,
        name=name,
        phone=phone,
        email=data.get("email", "").strip(),
        source="Landing page",
        notes=data.get("message", "").strip(),
        created_by=None,
    )
