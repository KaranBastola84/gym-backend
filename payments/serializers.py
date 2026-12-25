from decimal import Decimal

from rest_framework import serializers

from .models import Invoice, Payment, PaymentMethod, Refund


class InvoiceListSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    balance = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id",
            "number",
            "invoice_type",
            "member",
            "member_name",
            "plan_name",
            "discount_amount",
            "total",
            "amount_paid",
            "waived_amount",
            "balance",
            "created_at",
        ]
        read_only_fields = fields


class InvoiceSummarySerializer(serializers.ModelSerializer):
    balance = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id",
            "number",
            "invoice_type",
            "total",
            "amount_paid",
            "waived_amount",
            "balance",
            "created_at",
        ]
        read_only_fields = fields


class InvoiceDetailSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    member_code = serializers.CharField(source="member.member_code", read_only=True)
    balance = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id",
            "number",
            "invoice_type",
            "member",
            "member_name",
            "member_code",
            "membership",
            "plan_name",
            "plan_price",
            "admission_fee",
            "credit_amount",
            "discount_percent",
            "discount_amount",
            "discount_reason",
            "discount_approved_by",
            "offer_name",
            "regular_price",
            "final_price",
            "total",
            "amount_paid",
            "waived_amount",
            "balance",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PaymentListSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="invoice.number", read_only=True)
    member_name = serializers.CharField(source="invoice.member.full_name", read_only=True)
    received_by_username = serializers.CharField(source="received_by.username", read_only=True)
    voided = serializers.BooleanField(source="is_voided", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "invoice",
            "invoice_number",
            "member_name",
            "amount",
            "method",
            "paid_at",
            "reference",
            "received_by",
            "received_by_username",
            "voided",
            "voided_at",
            "void_reason",
            "created_at",
        ]
        read_only_fields = fields


class RefundSerializer(serializers.ModelSerializer):
    refunded_by_username = serializers.CharField(source="refunded_by.username", read_only=True)

    class Meta:
        model = Refund
        fields = [
            "id",
            "payment",
            "amount",
            "reason",
            "refunded_by",
            "refunded_by_username",
            "created_at",
        ]
        read_only_fields = fields


class PaymentDetailSerializer(PaymentListSerializer):
    refunds = RefundSerializer(many=True, read_only=True)

    class Meta(PaymentListSerializer.Meta):
        fields = [*PaymentListSerializer.Meta.fields, "refunds"]
        read_only_fields = fields


class PaymentMethodDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentMethod
        fields = ["id", "name", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError("This field may not be blank.")
        request = self.context.get("request")
        if request is not None:
            queryset = PaymentMethod.all_objects.filter(
                tenant=request.user.tenant, name__iexact=name
            )
            if self.instance is not None:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError("A payment method with this name already exists.")
        return name


class PaymentCreateSerializer(serializers.Serializer):
    invoice = serializers.PrimaryKeyRelatedField(queryset=Invoice.all_objects.all())
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    method = serializers.CharField(max_length=20)
    paid_at = serializers.DateField(required=False)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_method(self, value):
        method = value.strip()
        request = self.context.get("request")
        if request is not None and getattr(request.user, "tenant", None) is not None:
            configured = PaymentMethod.all_objects.filter(
                tenant=request.user.tenant, name__iexact=method
            ).first()
            if configured is not None:
                if not configured.is_active:
                    raise serializers.ValidationError("This payment method is inactive.")
                return configured.name
        if method in Payment.Method.values:
            return method
        raise serializers.ValidationError("Choose a valid payment method.")

    def validate_invoice(self, value):
        request = self.context.get("request")
        if request is not None and value.tenant_id != request.user.tenant_id:
            raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value

    def validate_paid_at(self, value):
        from django.utils import timezone

        if value > timezone.localdate():
            raise serializers.ValidationError("Payment date cannot be in the future.")
        return value


class PaymentVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)

    def validate_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("This field may not be blank.")
        return value.strip()


class RefundCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    reason = serializers.CharField(max_length=255)
    cancel_membership = serializers.BooleanField(required=False, default=False)

    def validate_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("This field may not be blank.")
        return value.strip()


class ReceiptGymSerializer(serializers.Serializer):
    gym_name = serializers.CharField()
    gym_address = serializers.CharField()
    gym_phone = serializers.CharField()
    gym_email = serializers.CharField()
    receipt_header = serializers.CharField()
    receipt_footer = serializers.CharField()


class ReceiptSerializer(serializers.Serializer):
    gym = ReceiptGymSerializer()
    invoice = InvoiceDetailSerializer()
    payments = PaymentListSerializer(many=True)
    balance = serializers.DecimalField(max_digits=10, decimal_places=2)
    generated_at = serializers.DateTimeField()
