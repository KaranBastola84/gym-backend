from django.db import transaction
from django.utils import timezone

from core.exceptions import DomainError
from core.tenancy import require_tenant

from .models import ClassBooking, GymClass

CLASS_FIELDS = (
    "name",
    "trainer",
    "starts_at",
    "duration_minutes",
    "capacity",
    "room",
    "notes",
    "is_active",
)


def _validate_class_data(*, tenant, data):
    if "name" in data:
        name = data["name"].strip()
        if len(name) < 2:
            raise DomainError("Enter the class name.", code="class_name")
        data["name"] = name
    trainer = data.get("trainer")
    if trainer is not None and trainer.tenant_id != tenant.id:
        raise DomainError("Trainer not found.", code="trainer_not_found")
    return data


def create_class(*, data, user):
    tenant = require_tenant(user)
    data = _validate_class_data(tenant=tenant, data=dict(data))
    return GymClass.all_objects.create(tenant=tenant, created_by=user, **data)


def update_class(*, gym_class, data, user):
    data = _validate_class_data(tenant=gym_class.tenant, data=dict(data))
    old_capacity = gym_class.capacity
    for field in CLASS_FIELDS:
        if field in data:
            setattr(gym_class, field, data[field])
    if gym_class.capacity < old_capacity:
        booked = ClassBooking.all_objects.filter(
            tenant=gym_class.tenant,
            gym_class=gym_class,
            status=ClassBooking.Status.BOOKED,
        ).count()
        if gym_class.capacity < booked:
            raise DomainError(
                f"There are already {booked} bookings. Capacity cannot be lower.",
                code="class_capacity_below_bookings",
            )
    gym_class.save()
    return gym_class


def deactivate_class(*, gym_class, user):
    if gym_class.is_active:
        gym_class.is_active = False
        gym_class.save(update_fields=["is_active", "updated_at"])
    return gym_class


def book_class(*, gym_class, member, user):
    """Book a member, enforce capacity and no double booking (FR-32)."""
    tenant = require_tenant(user)
    if member.tenant_id != tenant.id:
        raise DomainError("Member not found.", code="member_not_found")
    if member.archived_at is not None:
        raise DomainError("An archived member cannot book a class.", code="member_archived")
    with transaction.atomic():
        gym_class = GymClass.all_objects.select_for_update().get(
            pk=gym_class.pk, tenant=tenant
        )
        if not gym_class.is_active:
            raise DomainError("This class is inactive.", code="class_inactive")
        existing = ClassBooking.all_objects.filter(
            tenant=tenant, gym_class=gym_class, member=member
        ).first()
        if existing is not None:
            if existing.status == ClassBooking.Status.BOOKED:
                raise DomainError("This member is already booked.", code="already_booked")
            booked = ClassBooking.all_objects.filter(
                tenant=tenant, gym_class=gym_class, status=ClassBooking.Status.BOOKED
            ).count()
            if booked >= gym_class.capacity:
                raise DomainError("This class is full.", code="class_full")
            existing.status = ClassBooking.Status.BOOKED
            existing.cancelled_at = None
            existing.booked_by = user
            existing.save(update_fields=["status", "cancelled_at", "booked_by", "updated_at"])
            return existing
        booked = ClassBooking.all_objects.filter(
            tenant=tenant, gym_class=gym_class, status=ClassBooking.Status.BOOKED
        ).count()
        if booked >= gym_class.capacity:
            raise DomainError("This class is full.", code="class_full")
        return ClassBooking.all_objects.create(
            tenant=tenant,
            gym_class=gym_class,
            member=member,
            status=ClassBooking.Status.BOOKED,
            booked_by=user,
        )


def cancel_booking(*, booking, user):
    tenant = require_tenant(user)
    with transaction.atomic():
        booking = ClassBooking.all_objects.select_for_update().get(
            pk=booking.pk, tenant=tenant
        )
        if booking.status == ClassBooking.Status.BOOKED:
            booking.status = ClassBooking.Status.CANCELLED
            booking.cancelled_at = timezone.now()
            booking.save(update_fields=["status", "cancelled_at", "updated_at"])
    return booking
