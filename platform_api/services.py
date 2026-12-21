from django.db import transaction

from accounts.services import create_gym_admin as create_tenant_admin
from core.models import Tenant


@transaction.atomic
def create_gym(*, data):
    """Create one gym (a tenant)."""
    return Tenant.objects.create(**data)


@transaction.atomic
def create_gym_admin(*, gym, data, actor):
    """Create an admin account inside one gym (FR-44)."""
    return create_tenant_admin(gym=gym, data=data, actor=actor)
