from rest_framework import serializers

from .models import Equipment, EquipmentFault


class EquipmentSerializer(serializers.ModelSerializer):
    open_faults = serializers.SerializerMethodField()

    def get_open_faults(self, obj):
        return sum(
            1
            for fault in obj.faults.all()
            if fault.status != EquipmentFault.Status.RESOLVED
        )

    class Meta:
        model = Equipment
        fields = [
            "id",
            "name",
            "category",
            "serial_number",
            "purchase_date",
            "condition",
            "service_due_date",
            "notes",
            "is_active",
            "open_faults",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "open_faults", "created_at", "updated_at"]


class EquipmentWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Equipment
        fields = [
            "name",
            "category",
            "serial_number",
            "purchase_date",
            "condition",
            "service_due_date",
            "notes",
            "is_active",
        ]

    def validate_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter an equipment name.")
        return name


class EquipmentFaultSerializer(serializers.ModelSerializer):
    equipment_name = serializers.CharField(source="equipment.name", read_only=True)
    reported_by_username = serializers.CharField(source="reported_by.username", read_only=True)
    resolved_by_username = serializers.CharField(
        source="resolved_by.username", read_only=True, allow_null=True
    )

    class Meta:
        model = EquipmentFault
        fields = [
            "id",
            "equipment",
            "equipment_name",
            "description",
            "status",
            "reported_by",
            "reported_by_username",
            "resolved_by",
            "resolved_by_username",
            "resolved_at",
            "resolution_notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class FaultReportSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=1000)

    def validate_description(self, value):
        text = value.strip()
        if len(text) < 3:
            raise serializers.ValidationError("Describe the fault.")
        return text


class FaultUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=EquipmentFault.Status.choices)
    resolution_notes = serializers.CharField(
        max_length=1000, required=False, allow_blank=True
    )
