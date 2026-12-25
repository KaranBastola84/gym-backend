from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TenantScopedModel


class Attendance(TenantScopedModel):
    """One member visit per day (FR-27, FR-63 to FR-66)."""

    class Method(models.TextChoices):
        MANUAL = "manual", "Manual"
        FINGERPRINT = "fingerprint", "Fingerprint"
        CARD = "card", "Card"

    member = models.ForeignKey(
        "members.Member", on_delete=models.PROTECT, related_name="attendance"
    )
    date = models.DateField(default=timezone.localdate)
    check_in_at = models.DateTimeField(default=timezone.now)
    check_out_at = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=15, choices=Method.choices, default=Method.MANUAL)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_recorded",
        editable=False,
    )
    override_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "member", "date"],
                name="one_attendance_per_member_per_day",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "date"]),
            models.Index(fields=["tenant", "member", "date"]),
        ]
        ordering = ["-date", "-check_in_at", "-id"]

    def __str__(self):
        return f"{self.member} on {self.date}"


class StaffAttendance(TenantScopedModel):
    """One staff work day: check-in and check-out times (FR-29)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_attendance",
    )
    date = models.DateField(default=timezone.localdate)
    check_in_at = models.DateTimeField(default=timezone.now)
    check_out_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_attendance_recorded",
        editable=False,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user", "date"],
                name="one_staff_attendance_per_user_per_day",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "date"]),
            models.Index(fields=["tenant", "user", "date"]),
        ]
        ordering = ["-date", "-check_in_at", "-id"]

    def __str__(self):
        return f"{self.user} on {self.date}"


class Group(TenantScopedModel):
    """A named group of members for fast group check-in (FR-67, FR-68)."""

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="groups_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "name"], name="unique_group_name_per_tenant"
            ),
        ]
        indexes = [models.Index(fields=["tenant", "is_active"])]
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class GroupMember(TenantScopedModel):
    """A member in a group (FR-67)."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="members")
    member = models.ForeignKey(
        "members.Member", on_delete=models.PROTECT, related_name="group_memberships"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "group", "member"],
                name="unique_member_per_group",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "group"]),
            models.Index(fields=["tenant", "member"]),
        ]
        ordering = ["id"]

    def __str__(self):
        return f"{self.group} - {self.member}"
