from django.db import models

from core.tenancy import get_current_tenant


class TenantManager(models.Manager):
    """Reads are limited to the current tenant; no tenant means no rows (FR-61)."""

    def get_queryset(self):
        queryset = super().get_queryset()
        tenant = get_current_tenant()
        if tenant is None:
            return queryset.none()
        return queryset.filter(tenant=tenant)
