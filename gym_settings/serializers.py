from decimal import Decimal

from rest_framework import serializers

from .models import GymSettings


class GymSettingsSerializer(serializers.ModelSerializer):
    discount_max_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100")
    )

    class Meta:
        model = GymSettings
        fields = [
            "gym_name",
            "gym_address",
            "gym_phone",
            "gym_email",
            "receipt_header",
            "receipt_footer",
            "grace_days",
            "expiring_days",
            "reminder_days",
            "inactive_days",
            "rest_days",
            "discount_max_percent",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]
