from decimal import Decimal

from rest_framework import serializers

from .models import Offer, Plan


class PlanListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ["id", "name", "duration_days", "price", "admission_fee", "is_active"]
        read_only_fields = fields


class PlanDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = [
            "id",
            "name",
            "duration_days",
            "price",
            "admission_fee",
            "included_services",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PlanWriteSerializer(serializers.ModelSerializer):
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal(0))
    admission_fee = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal(0), required=False
    )
    duration_days = serializers.IntegerField(min_value=1)

    class Meta:
        model = Plan
        fields = [
            "name",
            "duration_days",
            "price",
            "admission_fee",
            "included_services",
        ]
        extra_kwargs = {"included_services": {"required": False}}

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError("This field may not be blank.")
        return name


class OfferSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    regular_price = serializers.SerializerMethodField()
    offer_price = serializers.SerializerMethodField()
    is_current = serializers.SerializerMethodField()

    def get_regular_price(self, obj):
        return str(obj.plan.price + obj.plan.admission_fee)

    def get_offer_price(self, obj):
        from django.utils import timezone

        from . import selectors

        today = timezone.localdate()
        is_current = obj.is_active and obj.start_date <= today <= obj.end_date
        return str(
            selectors.offer_public_price(plan=obj.plan, offer=obj if is_current else None)[
                "offer_price"
            ]
        )

    def get_is_current(self, obj):
        from django.utils import timezone

        today = timezone.localdate()
        return bool(obj.is_active and obj.start_date <= today <= obj.end_date)

    class Meta:
        model = Offer
        fields = [
            "id",
            "plan",
            "plan_name",
            "occasion_name",
            "start_date",
            "end_date",
            "is_active",
            "discount_type",
            "value",
            "free_admission",
            "bonus_days",
            "regular_price",
            "offer_price",
            "is_current",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "plan_name",
            "regular_price",
            "offer_price",
            "is_current",
            "created_at",
            "updated_at",
        ]


class OfferWriteSerializer(serializers.ModelSerializer):
    value = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal(0))

    class Meta:
        model = Offer
        fields = [
            "plan",
            "occasion_name",
            "start_date",
            "end_date",
            "is_active",
            "discount_type",
            "value",
            "free_admission",
            "bonus_days",
        ]
        extra_kwargs = {
            "is_active": {"required": False},
            "value": {"required": False},
            "free_admission": {"required": False},
            "bonus_days": {"required": False},
        }

    def validate_plan(self, value):
        request = self.context.get("request")
        if request is not None and value.tenant_id != request.user.tenant_id:
            raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value

    def validate_occasion_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the occasion name.")
        return name

    def validate(self, attrs):
        instance = self.instance
        start = attrs.get("start_date", getattr(instance, "start_date", None))
        end = attrs.get("end_date", getattr(instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError(
                {"end_date": "End date must be on or after the start date."}
            )
        discount_type = attrs.get("discount_type", getattr(instance, "discount_type", None))
        value = attrs.get("value", getattr(instance, "value", 0))
        if discount_type == Offer.DiscountType.PERCENT and value is not None and value > 100:
            raise serializers.ValidationError({"value": "Percent off cannot be more than 100."})
        return attrs
