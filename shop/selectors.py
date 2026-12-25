from django.db.models import Q

from .models import Product


def list_products(*, tenant, search=None, active_only=False, low_stock_only=False):
    queryset = Product.all_objects.filter(tenant=tenant)
    if active_only:
        queryset = queryset.filter(is_active=True)
    if low_stock_only:
        from django.db.models import F

        queryset = queryset.filter(stock_quantity__lte=F("low_stock_threshold"))
    if search:
        text = search.strip()
        queryset = queryset.filter(Q(name__icontains=text) | Q(sku__icontains=text))
    return queryset.order_by("name", "id")
