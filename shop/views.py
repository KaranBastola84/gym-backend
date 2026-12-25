from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole

from . import selectors, services
from .models import Product
from .serializers import (
    ProductSerializer,
    ProductWriteSerializer,
    SaleCreateSerializer,
    SaleInvoiceSerializer,
    SaleResponseSerializer,
    StockAdjustSerializer,
)


def _sale_data(invoice):
    items = list(invoice.items.all())
    return {
        "id": invoice.id,
        "number": invoice.number,
        "member": invoice.member_id,
        "member_name": invoice.member.full_name,
        "total": invoice.total,
        "amount_paid": invoice.amount_paid,
        "balance": invoice.balance,
        "created_at": invoice.created_at,
        "items": items,
    }


@extend_schema(tags=["Shop"])
@extend_schema_view(
    list=extend_schema(
        summary="List products",
        parameters=[
            OpenApiParameter("search", str, description="Match name or SKU."),
            OpenApiParameter("active", str, description="Set to 1 for active products."),
            OpenApiParameter("low_stock", str, description="Set to 1 for low-stock products."),
        ],
    ),
    retrieve=extend_schema(summary="Get one product"),
    create=extend_schema(summary="Add a product (admins only)"),
    partial_update=extend_schema(summary="Edit a product (admins only)"),
    deactivate=extend_schema(summary="Deactivate a product (admins only)"),
    adjust=extend_schema(
        summary="Add or remove stock (admins only)",
        request=StockAdjustSerializer,
        responses=ProductSerializer,
    ),
)
class ProductViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "deactivate", "adjust"):
            return [IsAuthenticated(), IsAdminRole()]
        return [IsAuthenticated()]

    def get_queryset(self):
        params = self.request.query_params
        tenant = getattr(self.request.user, "tenant", None)
        if self.action == "retrieve":
            return selectors.list_products(tenant=tenant)
        return selectors.list_products(
            tenant=tenant,
            search=params.get("search"),
            active_only=params.get("active") == "1",
            low_stock_only=params.get("low_stock") == "1",
        )

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
            return ProductWriteSerializer
        return ProductSerializer

    @extend_schema(request=ProductWriteSerializer, responses={201: ProductSerializer})
    def create(self, request):
        serializer = ProductWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = services.create_product(
            data=serializer.validated_data, user=request.user
        )
        return Response(ProductSerializer(product).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ProductWriteSerializer, responses=ProductSerializer)
    def partial_update(self, request, pk=None):
        serializer = ProductWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        product = services.update_product(
            product=self.get_object(), data=serializer.validated_data, user=request.user
        )
        return Response(ProductSerializer(product).data)

    @extend_schema(request=None, responses=ProductSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        product = services.deactivate_product(product=self.get_object(), user=request.user)
        return Response(ProductSerializer(product).data)

    @extend_schema(request=StockAdjustSerializer, responses=ProductSerializer)
    @action(detail=True, methods=["post"])
    def adjust(self, request, pk=None):
        serializer = StockAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = services.adjust_stock(
            product=self.get_object(),
            quantity_delta=serializer.validated_data["quantity_delta"],
            reason=serializer.validated_data["reason"],
            user=request.user,
        )
        return Response(ProductSerializer(product).data)


@extend_schema(tags=["Shop"])
class SaleViewSet(viewsets.GenericViewSet):
    """Shop sales with invoices and stock changes (FR-35). Staff and admins."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        summary="List shop sales",
        responses=SaleInvoiceSerializer(many=True),
    )
    def list(self, request):
        from payments.models import Invoice
        from payments.selectors import list_invoices

        tenant = request.user.tenant
        queryset = list_invoices(tenant=tenant, status="all").filter(
            invoice_type=Invoice.Type.SALE
        )
        page = self.paginate_queryset(queryset)
        if page is not None:
            data = [_sale_data(invoice) for invoice in page]
            return self.get_paginated_response(SaleInvoiceSerializer(data, many=True).data)
        data = [_sale_data(invoice) for invoice in queryset]
        return Response(SaleInvoiceSerializer(data, many=True).data)

    @extend_schema(
        summary="Record a shop sale",
        request=SaleCreateSerializer,
        responses={201: SaleResponseSerializer},
    )
    def create(self, request):
        serializer = SaleCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        product_ids = [item["product"] for item in data["items"]]
        products = {
            product.id: product
            for product in Product.all_objects.filter(
                tenant=request.user.tenant, pk__in=product_ids
            )
        }
        items = []
        for item in data["items"]:
            product = products.get(item["product"])
            if product is None:
                from core.exceptions import DomainError

                raise DomainError("One of the products was not found.", code="product_not_found")
            items.append({"product": product, "quantity": item["quantity"]})
        invoice, low_stock = services.create_sale(
            member=data["member"], items=items, user=request.user
        )
        body = {
            "invoice": _sale_data(invoice),
            "low_stock": ProductSerializer(low_stock, many=True).data,
        }
        return Response(SaleResponseSerializer(body).data, status=status.HTTP_201_CREATED)
