from decimal import Decimal

from rest_framework import serializers

from .models import Plan


class PlanListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ['id', 'name', 'duration_days', 'price', 'admission_fee', 'is_active']
        read_only_fields = fields


class PlanDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = [
            'id',
            'name',
            'duration_days',
            'price',
            'admission_fee',
            'included_services',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class PlanWriteSerializer(serializers.ModelSerializer):
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0')
    )
    admission_fee = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0'), required=False
    )
    duration_days = serializers.IntegerField(min_value=1)

    class Meta:
        model = Plan
        fields = [
            'name',
            'duration_days',
            'price',
            'admission_fee',
            'included_services',
        ]
        extra_kwargs = {'included_services': {'required': False}}

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError('This field may not be blank.')
        return name
