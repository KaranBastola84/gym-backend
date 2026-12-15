from django.db import transaction

from audit.models import AuditLog
from audit.services import record_audit

from .models import GymSettings

EDITABLE_FIELDS = (
    'gym_name',
    'gym_address',
    'gym_phone',
    'gym_email',
    'receipt_header',
    'receipt_footer',
    'grace_days',
    'expiring_days',
    'reminder_days',
    'discount_max_percent',
)


def get_settings(*, tenant):
    """Return the gym's settings, creating defaults on first use."""
    settings, _ = GymSettings.objects.get_or_create(
        tenant=tenant,
        defaults={'gym_name': tenant.name},
    )
    return settings


def update_settings(*, tenant, data, user):
    with transaction.atomic():
        settings = get_settings(tenant=tenant)
        GymSettings.objects.select_for_update().get(pk=settings.pk)
        old_values = {field: str(getattr(settings, field)) for field in data}
        for field in EDITABLE_FIELDS:
            if field in data:
                setattr(settings, field, data[field])
        settings.save()
        record_audit(
            actor=user,
            action=AuditLog.Action.UPDATE_SETTINGS,
            entity_type=AuditLog.Entity.SETTINGS,
            entity_id=settings.pk,
            summary='Updated gym settings',
            old_values=old_values,
            new_values={field: str(getattr(settings, field)) for field in data},
        )
    return settings
