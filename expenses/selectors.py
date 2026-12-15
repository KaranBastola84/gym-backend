from django.db.models import Q

from .models import Expense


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
    totals = {}
    for category, amount in queryset.values_list('category', 'amount'):
        totals[category] = totals.get(category, 0) + amount
    return [
        {'category': category, 'total': total}
        for category, total in sorted(totals.items())
    ]


def get_expenses_total(*, tenant, date_from=None, date_to=None):
    from decimal import Decimal

    queryset = Expense.all_objects.filter(tenant=tenant)
    if date_from:
        queryset = queryset.filter(expense_date__gte=date_from)
    if date_to:
        queryset = queryset.filter(expense_date__lte=date_to)
    total = Decimal('0.00')
    for amount in queryset.values_list('amount', flat=True):
        total += amount
    return total
