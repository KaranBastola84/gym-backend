from django.db import transaction

from accounts.models import User
from core.models import Tenant


@transaction.atomic
def create_gym(*, data):
    """Create one gym (a tenant)."""
    return Tenant.objects.create(**data)


@transaction.atomic
def create_gym_admin(*, gym, data):
    """Create an admin account inside one gym.

    The platform owner uses this to hand a new gym its first admin. That admin
    then creates the rest of the gym's accounts (FR-44).
    """
    data = dict(data)
    password = data.pop('password')
    return User.objects.create_user(
        password=password, role=User.Role.ADMIN, tenant=gym, **data
    )
