from core.exceptions import DomainError
from core.tenancy import get_current_tenant

from .models import AuditLog


def record_audit(
    *,
    actor,
    action,
    entity_type,
    entity_id='',
    summary='',
    old_values=None,
    new_values=None,
    tenant=None,
):
    """Add one audit entry. Entries are never edited or deleted (FR-48)."""
    tenant = tenant or getattr(actor, 'tenant', None) or get_current_tenant()
    if tenant is None:
        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return AuditLog.objects.create(
        tenant=tenant,
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        summary=summary,
        old_values=old_values or {},
        new_values=new_values or {},
    )
