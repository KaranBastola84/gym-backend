from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError

from .models import Expense


def _require_tenant(user):
    if user.tenant is None:
        raise DomainError(
            'This account is not attached to a tenant.', code='tenant_not_set'
        )
    return user.tenant


def record_expense(*, data, user):
    """Record an expense; admins only (FR-36)."""
    tenant = _require_tenant(user)
    expense = Expense.all_objects.create(tenant=tenant, recorded_by=user, **data)
    record_audit(
        actor=user,
        action=AuditLog.Action.EXPENSE,
        entity_type=AuditLog.Entity.EXPENSE,
        entity_id=expense.id,
        summary=f'Recorded {expense.category} expense {expense.amount}',
        new_values={
            'category': expense.category,
            'amount': str(expense.amount),
            'expense_date': str(expense.expense_date),
        },
    )
    return expense
