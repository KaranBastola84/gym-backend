from rest_framework import serializers

from members.models import Member
from trainers.models import Trainer

from .models import ClassBooking, GymClass


class GymClassSerializer(serializers.ModelSerializer):
    trainer_name = serializers.CharField(
        source="trainer.full_name", read_only=True, allow_null=True
    )
    booked_count = serializers.IntegerField(read_only=True)
    seats_left = serializers.SerializerMethodField()

    def get_seats_left(self, obj):
        booked = getattr(obj, "booked_count", None)
        if booked is None:
            booked = obj.bookings.filter(status=ClassBooking.Status.BOOKED).count()
        return max(obj.capacity - booked, 0)

    class Meta:
        model = GymClass
        fields = [
            "id",
            "name",
            "trainer",
            "trainer_name",
            "starts_at",
            "duration_minutes",
            "capacity",
            "room",
            "notes",
            "is_active",
            "booked_count",
            "seats_left",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "trainer_name",
            "booked_count",
            "seats_left",
            "created_at",
            "updated_at",
        ]


class GymClassWriteSerializer(serializers.ModelSerializer):
    trainer = serializers.PrimaryKeyRelatedField(
        queryset=Trainer.all_objects.all(), required=False, allow_null=True
    )
    capacity = serializers.IntegerField(min_value=1)
    duration_minutes = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = GymClass
        fields = [
            "name",
            "trainer",
            "starts_at",
            "duration_minutes",
            "capacity",
            "room",
            "notes",
            "is_active",
        ]
        extra_kwargs = {
            "is_active": {"required": False},
            "duration_minutes": {"required": False},
        }

    def validate_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the class name.")
        return name

    def validate_trainer(self, value):
        request = self.context.get("request")
        if value is not None and request is not None:
            if value.tenant_id != request.user.tenant_id:
                raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value


class ClassBookingSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    member_code = serializers.CharField(source="member.member_code", read_only=True)
    class_name = serializers.CharField(source="gym_class.name", read_only=True)
    starts_at = serializers.DateTimeField(source="gym_class.starts_at", read_only=True)

    class Meta:
        model = ClassBooking
        fields = [
            "id",
            "gym_class",
            "class_name",
            "starts_at",
            "member",
            "member_name",
            "member_code",
            "status",
            "cancelled_at",
            "created_at",
        ]
        read_only_fields = fields


class ClassBookingCreateSerializer(serializers.Serializer):
    member = serializers.PrimaryKeyRelatedField(queryset=Member.all_objects.all())

    def validate_member(self, value):
        request = self.context.get("request")
        if request is not None and value.tenant_id != request.user.tenant_id:
            raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value
