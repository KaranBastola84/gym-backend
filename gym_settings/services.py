from django.core.cache import cache
from django.db import transaction

from audit.models import AuditLog
from audit.services import record_audit

from .models import GymSettings

EDITABLE_FIELDS = (
    "gym_name",
    "gym_address",
    "gym_phone",
    "gym_email",
    "receipt_header",
    "receipt_footer",
    "grace_days",
    "expiring_days",
    "reminder_days",
    "inactive_days",
    "rest_days",
    "discount_max_percent",
)

SETTINGS_CACHE_TIMEOUT = 300


def settings_cache_key(tenant):
    return f"gym_settings:{tenant.pk}"


def get_settings(*, tenant):
    """Return the gym's settings, cached for reads and created on first use."""
    key = settings_cache_key(tenant)
    settings = cache.get(key)
    if settings is None:
        settings, _ = GymSettings.objects.get_or_create(
            tenant=tenant,
            defaults={"gym_name": tenant.name},
        )
        cache.set(key, settings, timeout=SETTINGS_CACHE_TIMEOUT)
    return settings


def update_settings(*, tenant, data, user):
    with transaction.atomic():
        settings, _ = GymSettings.objects.get_or_create(
            tenant=tenant,
            defaults={"gym_name": tenant.name},
        )
        settings = GymSettings.objects.select_for_update().get(pk=settings.pk)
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
            summary="Updated gym settings",
            old_values=old_values,
            new_values={field: str(getattr(settings, field)) for field in data},
        )
        transaction.on_commit(lambda: cache.delete(settings_cache_key(tenant)))
    return settings
