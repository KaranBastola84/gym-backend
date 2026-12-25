from .models import Offer, Plan

ACTIVE_CHOICES = ("active", "inactive", "all")


def list_plans(*, tenant, search=None, status="active"):
    """Plans of one gym, filtered by active state and name (FR-13)."""
    queryset = Plan.objects.filter(tenant=tenant)

    if status == "active":
        queryset = queryset.filter(is_active=True)
    elif status == "inactive":
        queryset = queryset.filter(is_active=False)

    if search:
        queryset = queryset.filter(name__icontains=search.strip())

    return queryset.order_by("name", "id")


def list_offers(*, tenant, plan_id=None, active_only=False, current_only=False, today=None):
    from django.db.models import Q
    from django.utils import timezone

    today = today or timezone.localdate()
    queryset = Offer.all_objects.filter(tenant=tenant).select_related("plan")
    if plan_id:
        queryset = queryset.filter(plan_id=plan_id)
    if active_only:
        queryset = queryset.filter(is_active=True)
    if current_only:
        queryset = queryset.filter(
            Q(is_active=True, start_date__lte=today, end_date__gte=today)
        )
    return queryset.order_by("-start_date", "-id")


def get_active_offer(*, tenant, plan, today=None):
    """The active offer for a plan on a date, if any (FR-87, FR-88)."""
    from django.utils import timezone

    today = today or timezone.localdate()
    return (
        Offer.all_objects.filter(
            tenant=tenant,
            plan=plan,
            is_active=True,
            start_date__lte=today,
            end_date__gte=today,
        )
        .order_by("-start_date", "-id")
        .first()
    )


def calculate_offer_price(*, plan, offer, admission_fee):
    """Return (plan_price, admission_fee, discount_amount) for an offer (FR-86)."""
    from decimal import ROUND_HALF_UP, Decimal

    zero = Decimal("0.00")
    if offer is None:
        return plan.price, admission_fee, zero
    if offer.discount_type == Offer.DiscountType.FIXED_PRICE:
        price = offer.value
        discount = max(plan.price - price, zero)
    elif offer.discount_type == Offer.DiscountType.PERCENT:
        discount = (plan.price * offer.value / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        price = plan.price - discount
    else:
        discount = min(offer.value, plan.price)
        price = plan.price - discount
    fee = zero if offer.free_admission else admission_fee
    return max(price, zero), fee, discount


def offer_public_price(*, plan, offer):
    """The full regular and offer total shown at payment (FR-87)."""
    regular_fee = plan.admission_fee
    regular_total = plan.price + regular_fee
    price, fee, _ = calculate_offer_price(plan=plan, offer=offer, admission_fee=regular_fee)
    return {
        "regular_price": regular_total,
        "offer_price": price + fee,
        "bonus_days": offer.bonus_days if offer else 0,
    }
