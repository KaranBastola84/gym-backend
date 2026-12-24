from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole
from core.query_params import date_range_params, parse_int_param

from . import selectors, services
from .models import Payment
from .serializers import (
    InvoiceDetailSerializer,
    InvoiceListSerializer,
    PaymentCreateSerializer,
    PaymentDetailSerializer,
    PaymentListSerializer,
    PaymentMethodDetailSerializer,
    PaymentVoidSerializer,
    ReceiptSerializer,
    RefundCreateSerializer,
    RefundSerializer,
)

INVOICE_Parameters = [
    OpenApiParameter("member", int, description="Only invoices of this member id."),
    OpenApiParameter(
        "status",
        str,
        enum=list(selectors.INVOICE_STATUS_CHOICES),
        description="Only paid or unpaid invoices.",
    ),
    OpenApiParameter("search", str, description="Match number, member name, phone or code."),
]
PAYMENT_Parameters = [
    OpenApiParameter("invoice", int, description="Only payments of this invoice id."),
    OpenApiParameter("member", int, description="Only payments of this member id."),
    OpenApiParameter(
        "method", str, enum=list(Payment.Method.values), description="Only this method."
    ),
    OpenApiParameter("date_from", str, description="Inclusive start date (YYYY-MM-DD)."),
    OpenApiParameter("date_to", str, description="Inclusive end date (YYYY-MM-DD)."),
]


@extend_schema(tags=["Billing"])
@extend_schema_view(
    list=extend_schema(
        summary="List invoices",
        description="Invoices of the signed-in user's gym (FR-18, FR-20).",
        parameters=INVOICE_Parameters,
    ),
    retrieve=extend_schema(summary="Get one invoice"),
    receipt=extend_schema(
        summary="Get receipt data",
        description="Gym details, invoice, payments and balance to print or download (FR-21).",
        responses=ReceiptSerializer,
    ),
)
class InvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        params = self.request.query_params
        member_id = parse_int_param(params.get("member"), "member")
        if self.action == "retrieve":
            return selectors.list_invoices(tenant=getattr(self.request.user, "tenant", None))
        return selectors.list_invoices(
            tenant=getattr(self.request.user, "tenant", None),
            member_id=member_id,
            status=params.get("status", "all"),
            search=params.get("search"),
        )

    def get_serializer_class(self):
        if self.action == "list":
            return InvoiceListSerializer
        if self.action == "receipt":
            return ReceiptSerializer
        return InvoiceDetailSerializer

    @extend_schema(responses=ReceiptSerializer)
    @action(detail=True, methods=["get"])
    def receipt(self, request, pk=None):
        invoice = self.get_object()
        data = selectors.get_receipt_data(invoice=invoice)
        return Response(ReceiptSerializer(data).data)


@extend_schema(tags=["Billing"])
@extend_schema_view(
    list=extend_schema(
        summary="List payments",
        description="Payments of the signed-in user's gym (FR-19). Voided ones stay listed.",
        parameters=PAYMENT_Parameters,
    ),
    retrieve=extend_schema(summary="Get one payment"),
    create=extend_schema(summary="Record a full or partial payment"),
    void=extend_schema(summary="Void a payment (admins only)"),
    refund=extend_schema(summary="Refund part or all of a payment (admins only)"),
)
class PaymentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("void", "refund"):
            return [IsAuthenticated(), IsAdminRole()]
        return [IsAuthenticated()]

    def _owner_filter(self):
        """Staff see only the payments they received; admins see all of the gym."""
        user = self.request.user
        return None if getattr(user, "is_admin", False) else user.id

    def get_queryset(self):
        params = self.request.query_params
        owner = self._owner_filter()
        if self.action == "retrieve":
            return selectors.list_payments(
                tenant=getattr(self.request.user, "tenant", None), received_by=owner
            )
        date_from, date_to = date_range_params(params)
        return selectors.list_payments(
            tenant=getattr(self.request.user, "tenant", None),
            invoice_id=parse_int_param(params.get("invoice"), "invoice"),
            member_id=parse_int_param(params.get("member"), "member"),
            method=params.get("method"),
            date_from=date_from,
            date_to=date_to,
            received_by=owner,
        )

    def get_serializer_class(self):
        if self.action == "list":
            return PaymentListSerializer
        if self.action == "create":
            return PaymentCreateSerializer
        if self.action == "void":
            return PaymentVoidSerializer
        if self.action == "refund":
            return RefundCreateSerializer
        return PaymentDetailSerializer

    @extend_schema(request=PaymentCreateSerializer, responses={201: PaymentDetailSerializer})
    def create(self, request, *args, **kwargs):
        serializer = PaymentCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        payment = services.record_payment(
            invoice=data["invoice"],
            amount=data["amount"],
            method=data["method"],
            paid_at=data.get("paid_at"),
            reference=data.get("reference", ""),
            user=request.user,
        )
        return Response(PaymentDetailSerializer(payment).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=PaymentVoidSerializer, responses=PaymentDetailSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        serializer = PaymentVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = services.void_payment(
            payment=self.get_object(),
            reason=serializer.validated_data["reason"],
            user=request.user,
        )
        return Response(PaymentDetailSerializer(payment).data)

    @extend_schema(request=RefundCreateSerializer, responses=RefundSerializer)
    @action(detail=True, methods=["post"])
    def refund(self, request, pk=None):
        serializer = RefundCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        refund = services.refund_payment(
            payment=self.get_object(),
            amount=data["amount"],
            reason=data["reason"],
            cancel_membership=data.get("cancel_membership", False),
            user=request.user,
        )
        return Response(RefundSerializer(refund).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Billing"])
@extend_schema_view(
    list=extend_schema(summary="List payment methods"),
    retrieve=extend_schema(summary="Get one payment method"),
    create=extend_schema(summary="Add a payment method (admins only)"),
    partial_update=extend_schema(summary="Edit a payment method (admins only)"),
    deactivate=extend_schema(summary="Deactivate a payment method (admins only)"),
)
class PaymentMethodViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    serializer_class = PaymentMethodDetailSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "deactivate"):
            return [IsAuthenticated(), IsAdminRole()]
        return [IsAuthenticated()]

    def get_queryset(self):
        return selectors.list_payment_methods(tenant=getattr(self.request.user, "tenant", None))

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        method = services.create_payment_method(data=serializer.validated_data, user=request.user)
        return Response(self.get_serializer(method).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        method = self.get_object()
        serializer = self.get_serializer(method, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        method = services.update_payment_method(
            method=method, data=serializer.validated_data, user=request.user
        )
        return Response(self.get_serializer(method).data)

    @extend_schema(request=None, responses=PaymentMethodDetailSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        method = services.deactivate_payment_method(method=self.get_object(), user=request.user)
        return Response(self.get_serializer(method).data)
