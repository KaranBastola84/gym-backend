from django.db.models import Q, Sum

from core.db import sum_money

from .models import Expense, ExpenseCategory


def list_expense_categories(*, tenant):
    return ExpenseCategory.all_objects.filter(tenant=tenant).order_by('name', 'id')


def list_expenses(
    *, tenant, date_from=None, date_to=None, category=None, search=None
):
    queryset = Expense.all_objects.filter(tenant=tenant).select_related('recorded_by')
    if date_from:
        queryset = queryset.filter(expense_date__gte=date_from)
    if date_to:
        queryset = queryset.filter(expense_date__lte=date_to)
    if category:
        queryset = queryset.filter(category__iexact=category.strip())
    if search:
        text = search.strip()
        queryset = queryset.filter(
            Q(category__icontains=text) | Q(description__icontains=text)
        )
    return queryset.order_by('-expense_date', '-id')


def get_expenses_by_category(*, tenant, date_from=None, date_to=None):
    queryset = Expense.all_objects.filter(tenant=tenant)
    if date_from:
        queryset = queryset.filter(expense_date__gte=date_from)
    if date_to:
        queryset = queryset.filter(expense_date__lte=date_to)
    rows = queryset.values('category').annotate(total=Sum('amount')).order_by('category')
    return [
        {'category': row['category'], 'total': row['total']} for row in rows
    ]


def get_expenses_total(*, tenant, date_from=None, date_to=None):
    queryset = Expense.all_objects.filter(tenant=tenant)
    if date_from:
        queryset = queryset.filter(expense_date__gte=date_from)
    if date_to:
        queryset = queryset.filter(expense_date__lte=date_to)
    return sum_money(queryset)
