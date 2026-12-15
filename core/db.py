from decimal import Decimal

from django.db.models import DecimalField, Sum
from django.db.models.functions import Coalesce

MONEY_OUTPUT = DecimalField(max_digits=14, decimal_places=2)
ZERO = Decimal('0.00')


def sum_money(queryset, expression='amount'):
    """Sum a money column in the database and return 0.00 when there are no rows."""
    total = queryset.aggregate(
        total=Coalesce(Sum(expression), ZERO, output_field=MONEY_OUTPUT)
    )['total']
    return total.quantize(ZERO)
