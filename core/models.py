from django.db import models

from core.managers import TenantManager
from core.tenancy import TenantNotSet, get_current_tenant


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Tenant(TimeStampedModel):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=60, unique=True)
    timezone = models.CharField(max_length=63, default='Asia/Kathmandu')
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class TenantScopedModel(TimeStampedModel):
    """Every business table inherits this so tenant filtering cannot be forgotten."""

    tenant = models.ForeignKey(
        Tenant, on_delete=models.PROTECT, related_name='+', editable=False
    )

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.tenant_id is None:
            tenant = get_current_tenant()
            if tenant is None:
                raise TenantNotSet(f'No current tenant while saving {type(self).__name__}.')
            self.tenant = tenant
        super().save(*args, **kwargs)
