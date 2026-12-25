from decimal import Decimal

from django.db import transaction

from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from core.tenancy import require_tenant
from payments.models import Invoice

from .models import Product, SaleItem

ZERO = Decimal("0.00")
PRODUCT_FIELDS = (
    "name",
    "sku",
    "price",
    "stock_quantity",
    "low_stock_threshold",
    "is_active",
)


def _validate_product_data(*, tenant, data, exclude_id=None):
    data = dict(data)
    if "name" in data:
        name = data["name"].strip()
        if len(name) < 2:
            raise DomainError("Enter the product name.", code="product_name")
        data["name"] = name
    if data.get("sku", "").strip():
        sku = data["sku"].strip()
        duplicate = Product.all_objects.filter(tenant=tenant, sku__iexact=sku)
        if exclude_id is not None:
            duplicate = duplicate.exclude(pk=exclude_id)
        if duplicate.exists():
            raise DomainError("A product with this SKU already exists.", code="sku_exists")
        data["sku"] = sku
    return data


def create_product(*, data, user):
    tenant = require_tenant(user)
    data = _validate_product_data(tenant=tenant, data=data)
    product = Product.all_objects.create(tenant=tenant, created_by=user, **data)
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.SALE,
        entity_id=product.id,
        summary=f"Created product {product.name}",
        new_values={"name": product.name, "price": str(product.price)},
    )
    return product


def update_product(*, product, data, user):
    data = _validate_product_data(tenant=product.tenant, data=data, exclude_id=product.pk)
    old_values = {"name": product.name, "price": str(product.price)}
    for field in PRODUCT_FIELDS:
        if field in data:
            setattr(product, field, data[field])
    product.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.SALE,
        entity_id=product.id,
        summary=f"Updated product {product.name}",
        old_values=old_values,
        new_values={"name": product.name, "price": str(product.price)},
    )
    return product


def deactivate_product(*, product, user):
    if product.is_active:
        product.is_active = False
        product.save(update_fields=["is_active", "updated_at"])
    return product


def adjust_stock(*, product, quantity_delta, reason, user):
    """Add or remove stock with a reason (FR-35). Stock can never go below zero."""
    tenant = require_tenant(user)
    reason = (reason or "").strip()
    if not reason:
        raise DomainError("A reason is required for a stock change.", code="stock_reason")
    try:
        delta = int(quantity_delta)
    except (TypeError, ValueError):
        raise DomainError(
            "Enter a whole number for the stock change.", code="stock_delta"
        ) from None
    if delta == 0:
        raise DomainError("Enter a stock change that is not zero.", code="stock_delta")
    with transaction.atomic():
        product = Product.all_objects.select_for_update().get(pk=product.pk, tenant=tenant)
        new_stock = product.stock_quantity + delta
        if new_stock < 0:
            raise DomainError(
                f"Only {product.stock_quantity} in stock. Stock cannot go below zero.",
                code="insufficient_stock",
            )
        product.stock_quantity = new_stock
        product.save(update_fields=["stock_quantity", "updated_at"])
        record_audit(
            actor=user,
            action=AuditLog.Action.UPDATE,
            entity_type=AuditLog.Entity.SALE,
            entity_id=product.id,
            summary=f"Stock of {product.name} changed by {delta}",
            old_values={"stock_quantity": new_stock - delta},
            new_values={"stock_quantity": new_stock, "reason": reason},
        )
    return product


def create_sale(*, member, items, user):
    """Record a shop sale, create its invoice and reduce stock atomically (FR-18, FR-35)."""
    tenant = require_tenant(user)
    if member.tenant_id != tenant.id:
        raise DomainError("Member not found.", code="member_not_found")
    if member.archived_at is not None:
        raise DomainError("An archived member cannot buy products.", code="member_archived")
    if not items:
        raise DomainError("Add at least one product to the sale.", code="sale_empty")
    quantities = {}
    for item in items:
        product = item["product"]
        quantity = item.get("quantity", 0)
        if quantity < 1:
            raise DomainError("Quantity must be 1 or more.", code="sale_quantity")
        quantities[product.pk] = quantities.get(product.pk, 0) + quantity
    with transaction.atomic():
        products = list(
            Product.all_objects.select_for_update()
            .filter(tenant=tenant, pk__in=sorted(quantities))
            .order_by("pk")
        )
        if len(products) != len(quantities):
            raise DomainError("One of the products was not found.", code="product_not_found")
        lines = []
        total = ZERO
        for product in products:
            quantity = quantities[product.pk]
            if not product.is_active:
                raise DomainError(f"{product.name} is inactive.", code="product_inactive")
            if quantity > product.stock_quantity:
                raise DomainError(
                    f"Only {product.stock_quantity} of {product.name} in stock.",
                    code="insufficient_stock",
                )
            line_total = product.price * quantity
            total += line_total
            lines.append((product, quantity, product.price, line_total))
        invoice = Invoice.all_objects.create(
            tenant=tenant,
            member=member,
            invoice_type=Invoice.Type.SALE,
            plan_name="Shop sale",
            total=total,
            regular_price=total,
            final_price=total,
            created_by=user,
        )
        invoice.number = f"INV-{invoice.pk:06d}"
        invoice.save(update_fields=["number", "updated_at"])
        for product, quantity, unit_price, line_total in lines:
            SaleItem.all_objects.create(
                tenant=tenant,
                invoice=invoice,
                product=product,
                product_name=product.name,
                quantity=quantity,
                unit_price=unit_price,
                line_total=line_total,
            )
            product.stock_quantity -= quantity
            product.save(update_fields=["stock_quantity", "updated_at"])
        low_stock = [
            product for product in products if product.stock_quantity <= product.low_stock_threshold
        ]
        record_audit(
            actor=user,
            action=AuditLog.Action.CREATE,
            entity_type=AuditLog.Entity.INVOICE,
            entity_id=invoice.id,
            summary=f"Shop sale {invoice.number} for {member.member_code}",
            new_values={
                "invoice": invoice.number,
                "total": str(total),
                "items": len(lines),
            },
        )
    return invoice, low_stock
