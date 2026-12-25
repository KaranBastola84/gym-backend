from django.db.models import Count, Q

from .models import ClassBooking, GymClass


def list_classes(*, tenant, date_from=None, date_to=None, active_only=False, trainer_id=None):
    queryset = GymClass.all_objects.filter(tenant=tenant).select_related("trainer")
    if active_only:
        queryset = queryset.filter(is_active=True)
    if trainer_id:
        queryset = queryset.filter(trainer_id=trainer_id)
    if date_from:
        queryset = queryset.filter(starts_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(starts_at__date__lte=date_to)
    return queryset.annotate(
        booked_count=Count(
            "bookings", filter=Q(bookings__status=ClassBooking.Status.BOOKED)
        )
    ).order_by("starts_at", "id")


def list_bookings(*, tenant, class_id=None, member_id=None, status=None):
    queryset = ClassBooking.all_objects.filter(tenant=tenant).select_related(
        "gym_class", "member", "booked_by"
    )
    if class_id:
        queryset = queryset.filter(gym_class_id=class_id)
    if member_id:
        queryset = queryset.filter(member_id=member_id)
    if status:
        queryset = queryset.filter(status=status)
    return queryset.order_by("-created_at", "-id")
