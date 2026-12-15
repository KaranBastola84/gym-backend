from django.db.models import Q

from .models import Member

STATUS_CHOICES = ('active', 'archived', 'all')


def count_new_members(*, tenant, date_from=None, date_to=None):
    queryset = Member.objects.filter(tenant=tenant)
    if date_from:
        queryset = queryset.filter(join_date__gte=date_from)
    if date_to:
        queryset = queryset.filter(join_date__lte=date_to)
    return queryset.count()


def list_members(*, tenant, search=None, status='active'):
    """Members of one gym, filtered by status and search text (FR-08)."""
    queryset = Member.objects.filter(tenant=tenant)

    if status == 'active':
        queryset = queryset.filter(archived_at__isnull=True)
    elif status == 'archived':
        queryset = queryset.filter(archived_at__isnull=False)

    if search:
        search = search.strip()
        queryset = queryset.filter(
            Q(full_name__icontains=search)
            | Q(phone__icontains=search)
            | Q(member_code__icontains=search)
        )

    return queryset.order_by('full_name', 'id')
