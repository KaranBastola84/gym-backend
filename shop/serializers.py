from rest_framework import serializers

from members.models import Member

from .models import Product, SaleItem


class ProductSerializer(serializers.ModelSerializer):
    is_low_stock = serializers.BooleanField(read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "sku",
            "price",
            "stock_quantity",
            "low_stock_threshold",
            "is_low_stock",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_low_stock", "created_at", "updated_at"]


class ProductWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = [
            "name",
            "sku",
            "price",
            "stock_quantity",
            "low_stock_threshold",
            "is_active",
        ]
        extra_kwargs = {
            "sku": {"required": False},
            "price": {"required": False},
            "stock_quantity": {"required": False},
            "low_stock_threshold": {"required": False},
            "is_active": {"required": False},
        }

    def validate_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the product name.")
        return name


class StockAdjustSerializer(serializers.Serializer):
    quantity_delta = serializers.IntegerField()
    reason = serializers.CharField(max_length=255)

    def validate_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("This field may not be blank.")
        return value.strip()


class SaleItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleItem
        fields = [
            "id",
            "product",
            "product_name",
            "quantity",
            "unit_price",
            "line_total",
        ]
        read_only_fields = fields


class SaleItemInputSerializer(serializers.Serializer):
    product = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)


class SaleCreateSerializer(serializers.Serializer):
    member = serializers.PrimaryKeyRelatedField(queryset=Member.all_objects.all())
    items = SaleItemInputSerializer(many=True)

    def validate_member(self, value):
        request = self.context.get("request")
        if request is not None and value.tenant_id != request.user.tenant_id:
            raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError("Add at least one product to the sale.")
        return value


class SaleInvoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    number = serializers.CharField()
    member = serializers.IntegerField()
    member_name = serializers.CharField()
    total = serializers.DecimalField(max_digits=10, decimal_places=2)
    amount_paid = serializers.DecimalField(max_digits=10, decimal_places=2)
    balance = serializers.DecimalField(max_digits=10, decimal_places=2)
    created_at = serializers.DateTimeField()
    items = SaleItemSerializer(many=True)


class SaleResponseSerializer(serializers.Serializer):
    invoice = SaleInvoiceSerializer()
    low_stock = ProductSerializer(many=True)
