from .models import Plan

ACTIVE_CHOICES = ('active', 'inactive', 'all')


def list_plans(*, tenant, search=None, status='active'):
    """Plans of one gym, filtered by active state and name (FR-13)."""
    queryset = Plan.objects.filter(tenant=tenant)

    if status == 'active':
        queryset = queryset.filter(is_active=True)
    elif status == 'inactive':
        queryset = queryset.filter(is_active=False)

    if search:
        queryset = queryset.filter(name__icontains=search.strip())

    return queryset.order_by('name', 'id')
