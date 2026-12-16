from django.db.models import Q

from .models import LoginActivity, User


def list_staff(*, tenant_id, role=None, is_active=None):
    if tenant_id is None:
        return User.objects.none()
    queryset = User.objects.filter(tenant_id=tenant_id).order_by('date_joined')
    if role in User.Role.values:
        queryset = queryset.filter(role=role)
    if is_active in ('true', 'false'):
        queryset = queryset.filter(is_active=is_active == 'true')
    return queryset


def list_login_activity(
    *, tenant, username=None, action=None, date_from=None, date_to=None, limit=500
):
    queryset = LoginActivity.objects.filter(tenant=tenant).select_related('user')
    if username:
        queryset = queryset.filter(
            Q(user__username__iexact=username) | Q(identifier__iexact=username)
        )
    if action in LoginActivity.Action.values:
        queryset = queryset.filter(action=action)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    return queryset[:limit]
