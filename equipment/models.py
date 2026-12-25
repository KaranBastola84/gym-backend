from django.conf import settings
from django.db import models

from core.models import TenantScopedModel


class Equipment(TenantScopedModel):
    """A gym equipment record (FR-33)."""

    class Condition(models.TextChoices):
        GOOD = "good", "Good"
        FAIR = "fair", "Fair"
        POOR = "poor", "Poor"
        NEEDS_REPAIR = "needs_repair", "Needs repair"

    name = models.CharField(max_length=150)
    category = models.CharField(max_length=80, blank=True)
    serial_number = models.CharField(max_length=80, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    condition = models.CharField(max_length=15, choices=Condition.choices, default=Condition.GOOD)
    service_due_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="equipment_created",
        editable=False,
    )

    class Meta:
        indexes = [
            models.Index(fields=["tenant", "is_active"]),
            models.Index(fields=["tenant", "service_due_date"]),
            models.Index(fields=["tenant", "name"]),
        ]
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class EquipmentFault(TenantScopedModel):
    """A reported equipment fault and its repair log (FR-34)."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_REPAIR = "in_repair", "In repair"
        RESOLVED = "resolved", "Resolved"

    equipment = models.ForeignKey(Equipment, on_delete=models.CASCADE, related_name="faults")
    description = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="faults_reported",
        editable=False,
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="faults_resolved",
        editable=False,
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["tenant", "equipment"]),
            models.Index(fields=["tenant", "status"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.equipment} fault ({self.status})"
