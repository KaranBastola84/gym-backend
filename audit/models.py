from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Append-only trail of changes to payments, memberships, prices and accounts (FR-43)."""

    class Action(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        DEACTIVATE = "deactivate", "Deactivate"
        ACTIVATE = "activate", "Activate"
        RESET_PASSWORD = "reset_password", "Reset password"
        ASSIGN = "assign", "Assign membership"
        RENEW = "renew", "Renew membership"
        UPGRADE = "upgrade", "Upgrade membership"
        CANCEL = "cancel", "Cancel membership"
        FREEZE = "freeze", "Freeze membership"
        UNFREEZE = "unfreeze", "Unfreeze membership"
        PAYMENT = "payment", "Record payment"
        VOID = "void", "Void payment"
        REFUND = "refund", "Refund payment"
        UPDATE_SETTINGS = "update_settings", "Update settings"
        EXPENSE = "expense", "Record expense"
        DISCOUNT = "discount", "Give discount"
        ASSIGN_TRAINER = "assign_trainer", "Assign trainer"
        REPORT_FAULT = "report_fault", "Report equipment fault"
        RESOLVE_FAULT = "resolve_fault", "Update equipment fault"

    class Entity(models.TextChoices):
        STAFF = "staff", "Staff account"
        PLAN = "plan", "Plan"
        MEMBERSHIP = "membership", "Membership"
        INVOICE = "invoice", "Invoice"
        PAYMENT = "payment", "Payment"
        SETTINGS = "settings", "Gym settings"
        EXPENSE = "expense", "Expense"
        PAYMENT_METHOD = "payment_method", "Payment method"
        EXPENSE_CATEGORY = "expense_category", "Expense category"
        MEMBER = "member", "Member"
        TRAINER = "trainer", "Trainer"
        EQUIPMENT = "equipment", "Equipment"
        ENQUIRY = "enquiry", "Enquiry"
        SALE = "sale", "Shop sale"

    tenant = models.ForeignKey(
        "core.Tenant", on_delete=models.PROTECT, related_name="+", editable=False
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        editable=False,
    )
    action = models.CharField(max_length=40, choices=Action.choices)
    entity_type = models.CharField(max_length=40, choices=Entity.choices)
    entity_id = models.CharField(max_length=40, blank=True)
    summary = models.CharField(max_length=255, blank=True)
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["tenant", "-created_at"]),
            models.Index(fields=["tenant", "action"]),
            models.Index(fields=["tenant", "entity_type"]),
        ]

    def __str__(self):
        return f"{self.action} {self.entity_type} {self.entity_id}"
