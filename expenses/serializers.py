from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from .models import Expense


class ExpenseSerializer(serializers.ModelSerializer):
    recorded_by_username = serializers.CharField(
        source='recorded_by.username', read_only=True
    )

    class Meta:
        model = Expense
        fields = [
            'id',
            'category',
            'description',
            'amount',
            'expense_date',
            'recorded_by',
            'recorded_by_username',
            'created_at',
        ]
        read_only_fields = fields


class ExpenseCreateSerializer(serializers.ModelSerializer):
    amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0.01')
    )

    class Meta:
        model = Expense
        fields = ['category', 'description', 'amount', 'expense_date']
        extra_kwargs = {
            'description': {'required': False},
            'expense_date': {'required': False},
        }

    def validate_category(self, value):
        category = value.strip()
        if not category:
            raise serializers.ValidationError('This field may not be blank.')
        return category

    def validate_expense_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError('Expense date cannot be in the future.')
        return value
