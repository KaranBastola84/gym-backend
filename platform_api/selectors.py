from django.db.models import Q

from accounts.models import User
from core.models import Tenant


def list_gyms(search=None):
    """All gyms. Only the platform owner calls this."""
    queryset = Tenant.objects.order_by("name")
    if search:
        queryset = queryset.filter(Q(name__icontains=search) | Q(slug__icontains=search))
    return queryset


def get_gym(*, gym_id):
    return Tenant.objects.filter(pk=gym_id).first()


def list_gym_admins(*, gym):
    return (
        User.objects.filter(tenant=gym, role=User.Role.ADMIN)
        .select_related("tenant")
        .order_by("date_joined")
    )


def list_users(*, gym_id=None, role=None, is_active=None, search=None):
    """Every account on the platform, across all gyms."""
    queryset = User.objects.select_related("tenant").order_by("tenant__name", "date_joined")
    if gym_id is not None:
        queryset = queryset.filter(tenant_id=gym_id)
    if role in User.Role.values:
        queryset = queryset.filter(role=role)
    if is_active in ("true", "false"):
        queryset = queryset.filter(is_active=is_active == "true")
    if search:
        queryset = queryset.filter(
            Q(username__icontains=search)
            | Q(email__icontains=search)
            | Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
        )
    return queryset
