from .models import AuditLog


def list_audit_logs(
    *, tenant, actor_username=None, action=None, entity_type=None, date_from=None, date_to=None
):
    """Audit entries of one gym, newest first (FR-47)."""
    queryset = AuditLog.objects.filter(tenant=tenant).select_related("actor")
    if actor_username:
        queryset = queryset.filter(actor__username__iexact=actor_username.strip())
    if action in AuditLog.Action.values:
        queryset = queryset.filter(action=action)
    if entity_type in AuditLog.Entity.values:
        queryset = queryset.filter(entity_type=entity_type)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    return queryset.order_by("-created_at", "-id")
