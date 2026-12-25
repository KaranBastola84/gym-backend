from django.db.models import Count, Q

from .models import Trainer


def list_trainers(*, tenant, search=None, active_only=False):
    queryset = Trainer.all_objects.filter(tenant=tenant).annotate(
        member_count=Count("members", filter=Q(members__archived_at__isnull=True))
    )
    if active_only:
        queryset = queryset.filter(is_active=True)
    if search:
        text = search.strip()
        queryset = queryset.filter(
            Q(full_name__icontains=text) | Q(specialty__icontains=text)
        )
    return queryset.order_by("full_name", "id")
