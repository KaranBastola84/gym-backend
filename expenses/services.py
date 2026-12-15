from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from core.tenancy import require_tenant

from .models import Expense, ExpenseCategory


def record_expense(*, data, user):
    """Record an expense; admins only (FR-36)."""
    tenant = require_tenant(user)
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


def _ensure_unique_category_name(*, tenant, name, exclude_id=None):
    queryset = ExpenseCategory.all_objects.filter(tenant=tenant, name__iexact=name)
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    if queryset.exists():
        raise DomainError(
            'An expense category with this name already exists.',
            code='expense_category_exists',
        )


def create_expense_category(*, data, user):
    tenant = require_tenant(user)
    name = data['name'].strip()
    _ensure_unique_category_name(tenant=tenant, name=name)
    category = ExpenseCategory.all_objects.create(
        tenant=tenant, name=name, created_by=user
    )
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.EXPENSE_CATEGORY,
        entity_id=category.id,
        summary=f'Created expense category {category.name}',
        new_values={'name': category.name, 'is_active': category.is_active},
    )
    return category


def update_expense_category(*, category, data, user):
    old_values = {'name': category.name, 'is_active': category.is_active}
    if 'name' in data:
        name = data['name'].strip()
        _ensure_unique_category_name(
            tenant=category.tenant, name=name, exclude_id=category.pk
        )
        category.name = name
    category.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.EXPENSE_CATEGORY,
        entity_id=category.id,
        summary=f'Updated expense category {category.name}',
        old_values=old_values,
        new_values={'name': category.name, 'is_active': category.is_active},
    )
    return category


def deactivate_expense_category(*, category, user):
    if category.is_active:
        category.is_active = False
        category.save(update_fields=['is_active', 'updated_at'])
        record_audit(
            actor=user,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.EXPENSE_CATEGORY,
            entity_id=category.id,
            summary=f'Deactivated expense category {category.name}',
            old_values={'is_active': True},
            new_values={'is_active': False},
        )
    return category
