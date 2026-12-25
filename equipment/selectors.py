from django.db.models import Q
from django.utils import timezone

from .models import Equipment, EquipmentFault


def list_equipment(*, tenant, search=None, active_only=False, condition=None):
    queryset = Equipment.all_objects.filter(tenant=tenant)
    if active_only:
        queryset = queryset.filter(is_active=True)
    if condition:
        queryset = queryset.filter(condition=condition)
    if search:
        text = search.strip()
        queryset = queryset.filter(
            Q(name__icontains=text)
            | Q(category__icontains=text)
            | Q(serial_number__icontains=text)
        )
    return queryset.order_by("name", "id")


def list_faults(*, tenant, equipment_id=None, status=None):
    queryset = EquipmentFault.all_objects.filter(tenant=tenant).select_related(
        "equipment", "reported_by", "resolved_by"
    )
    if equipment_id:
        queryset = queryset.filter(equipment_id=equipment_id)
    if status:
        queryset = queryset.filter(status=status)
    return queryset.order_by("-created_at", "-id")


def list_due_service(*, tenant, today=None):
    today = today or timezone.localdate()
    return (
        Equipment.all_objects.filter(
            tenant=tenant, is_active=True, service_due_date__lte=today
        )
        .order_by("service_due_date", "name")
    )
