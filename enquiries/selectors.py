from django.db.models import Q
from django.utils import timezone

from .models import Enquiry


def list_enquiries(*, tenant, status=None, search=None, due_only=False, today=None):
    today = today or timezone.localdate()
    queryset = Enquiry.all_objects.filter(tenant=tenant).select_related("created_by")
    if status:
        queryset = queryset.filter(status=status)
    if search:
        text = search.strip()
        queryset = queryset.filter(
            Q(name__icontains=text) | Q(phone__icontains=text) | Q(email__icontains=text)
        )
    if due_only:
        queryset = queryset.filter(
            follow_up_date__lte=today, status__in=["new", "contacted"]
        )
    return queryset.order_by("-created_at", "-id")
