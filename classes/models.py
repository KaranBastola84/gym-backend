from django.conf import settings
from django.db import models

from core.models import TenantScopedModel


class GymClass(TenantScopedModel):
    """A scheduled class with a trainer and a capacity (FR-32)."""

    name = models.CharField(max_length=120)
    trainer = models.ForeignKey(
        "trainers.Trainer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="classes",
    )
    starts_at = models.DateTimeField()
    duration_minutes = models.PositiveSmallIntegerField(default=60)
    capacity = models.PositiveSmallIntegerField(default=10)
    room = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="classes_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(capacity__gte=1), name="class_capacity_at_least_one"
            ),
            models.CheckConstraint(
                condition=models.Q(duration_minutes__gte=1),
                name="class_duration_at_least_one_minute",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "starts_at"]),
            models.Index(fields=["tenant", "is_active"]),
        ]
        ordering = ["starts_at", "id"]

    def __str__(self):
        return f"{self.name} at {self.starts_at}"


class ClassBooking(TenantScopedModel):
    """A member booked on a class. One booking per member per class (FR-32)."""

    class Status(models.TextChoices):
        BOOKED = "booked", "Booked"
        CANCELLED = "cancelled", "Cancelled"

    gym_class = models.ForeignKey(GymClass, on_delete=models.CASCADE, related_name="bookings")
    member = models.ForeignKey(
        "members.Member", on_delete=models.PROTECT, related_name="class_bookings"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.BOOKED)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    booked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="class_bookings_made",
        editable=False,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "gym_class", "member"],
                name="unique_class_booking_per_member",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["booked", "cancelled"]),
                name="class_booking_valid_status",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "gym_class", "status"]),
            models.Index(fields=["tenant", "member"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.member} in {self.gym_class}"
