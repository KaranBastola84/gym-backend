from rest_framework import serializers

from .models import Trainer


class TrainerSerializer(serializers.ModelSerializer):
    member_count = serializers.IntegerField(read_only=True)
    username = serializers.CharField(source="user.username", read_only=True, allow_null=True)

    class Meta:
        model = Trainer
        fields = [
            "id",
            "full_name",
            "phone",
            "specialty",
            "working_hours",
            "bio",
            "is_active",
            "user",
            "username",
            "member_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "username", "member_count", "created_at", "updated_at"]


class TrainerWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Trainer
        fields = ["full_name", "phone", "specialty", "working_hours", "bio", "is_active", "user"]

    def validate_full_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the trainer's full name.")
        return name
