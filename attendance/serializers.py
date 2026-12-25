from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from members.models import Member

from . import selectors
from .models import Attendance, Group, GroupMember, Holiday, MemberCredential, StaffAttendance


class AttendanceSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    member_code = serializers.CharField(source="member.member_code", read_only=True)
    recorded_by_username = serializers.CharField(source="recorded_by.username", read_only=True)
    date_bs = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_date_bs(self, obj):
        from core.bs_date import ad_to_bs

        converted = ad_to_bs(obj.date)
        return converted["bs"] if converted else None

    class Meta:
        model = Attendance
        fields = [
            "id",
            "member",
            "member_name",
            "member_code",
            "date",
            "date_bs",
            "check_in_at",
            "check_out_at",
            "method",
            "override_reason",
            "recorded_by",
            "recorded_by_username",
            "created_at",
        ]
        read_only_fields = fields


class CheckInWarningSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()


class CheckInSerializer(serializers.Serializer):
    member = serializers.IntegerField(required=False)
    member_code = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    name = serializers.CharField(required=False, allow_blank=True)
    method = serializers.ChoiceField(
        choices=Attendance.Method.choices, required=False, default=Attendance.Method.MANUAL
    )
    override_reason = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate(self, attrs):
        lookups = [
            attrs.get("member"),
            attrs.get("member_code"),
            attrs.get("phone"),
            attrs.get("name"),
        ]
        if sum(1 for value in lookups if value) != 1:
            raise serializers.ValidationError(
                "Give exactly one of member, member_code, phone or name."
            )
        request = self.context["request"]
        attrs["resolved_member"] = selectors.resolve_member(
            tenant=request.user.tenant,
            member_id=attrs.get("member"),
            member_code=attrs.get("member_code"),
            phone=attrs.get("phone"),
            name=attrs.get("name"),
        )
        return attrs


class CheckInGreetingSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()


class CheckInBadgeSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()


class CheckInResponseSerializer(serializers.Serializer):
    attendance = AttendanceSerializer()
    already_checked_in = serializers.BooleanField()
    warnings = CheckInWarningSerializer(many=True)
    greetings = CheckInGreetingSerializer(many=True, required=False, default=list)
    badges_earned = CheckInBadgeSerializer(many=True, required=False, default=list)


class StaffAttendanceSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    name = serializers.SerializerMethodField()
    recorded_by_username = serializers.CharField(source="recorded_by.username", read_only=True)

    @extend_schema_field(serializers.CharField)
    def get_name(self, obj):
        full = f"{obj.user.first_name} {obj.user.last_name}".strip()
        return full or obj.user.username

    class Meta:
        model = StaffAttendance
        fields = [
            "id",
            "user",
            "username",
            "name",
            "date",
            "check_in_at",
            "check_out_at",
            "note",
            "recorded_by",
            "recorded_by_username",
            "created_at",
        ]
        read_only_fields = fields


class StaffAttendanceCreateSerializer(serializers.Serializer):
    user = serializers.IntegerField(required=False)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class StaffAttendanceCheckInResponseSerializer(serializers.Serializer):
    attendance = StaffAttendanceSerializer()
    already_checked_in = serializers.BooleanField()


class GroupMemberSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    member_code = serializers.CharField(source="member.member_code", read_only=True)
    phone = serializers.CharField(source="member.phone", read_only=True)

    class Meta:
        model = GroupMember
        fields = ["id", "member", "member_code", "member_name", "phone", "created_at"]
        read_only_fields = fields


class GroupSerializer(serializers.ModelSerializer):
    member_count = serializers.SerializerMethodField()
    members = serializers.SerializerMethodField()

    def _members(self, obj):
        return (
            GroupMember.all_objects.filter(tenant=obj.tenant, group=obj)
            .select_related("member")
            .order_by("member__full_name", "id")
        )

    @extend_schema_field(serializers.IntegerField)
    def get_member_count(self, obj):
        return self._members(obj).count()

    @extend_schema_field(GroupMemberSerializer(many=True))
    def get_members(self, obj):
        return GroupMemberSerializer(self._members(obj), many=True).data

    class Meta:
        model = Group
        fields = [
            "id",
            "name",
            "description",
            "is_active",
            "member_count",
            "members",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class GroupCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(required=False, allow_blank=True, default="")


class GroupUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class GroupMemberAddSerializer(serializers.Serializer):
    member = serializers.PrimaryKeyRelatedField(queryset=Member.all_objects.all())

    def validate_member(self, value):
        request = self.context.get("request")
        if request is not None and value.tenant_id != request.user.tenant_id:
            raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value


class GroupCheckInSerializer(serializers.Serializer):
    override_reason = serializers.CharField(max_length=255, required=False, allow_blank=True)
    method = serializers.ChoiceField(
        choices=Attendance.Method.choices, required=False, default=Attendance.Method.MANUAL
    )


class GroupCheckInResultSerializer(serializers.Serializer):
    member = serializers.IntegerField()
    member_code = serializers.CharField()
    member_name = serializers.CharField()
    status = serializers.CharField()
    message = serializers.CharField()
    warnings = CheckInWarningSerializer(many=True)


class GroupCheckInResponseSerializer(serializers.Serializer):
    group = serializers.IntegerField()
    group_name = serializers.CharField()
    checked_in = serializers.IntegerField()
    already_checked_in = serializers.IntegerField()
    skipped = serializers.IntegerField()
    results = GroupCheckInResultSerializer(many=True)


class MemberCredentialSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    member_code = serializers.CharField(source="member.member_code", read_only=True)
    enrolled_by_username = serializers.CharField(source="enrolled_by.username", read_only=True)

    class Meta:
        model = MemberCredential
        fields = [
            "id",
            "member",
            "member_name",
            "member_code",
            "kind",
            "label",
            "consent_given",
            "is_active",
            "enrolled_by_username",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class MemberCredentialCreateSerializer(serializers.Serializer):
    member = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=MemberCredential.Kind.choices)
    code = serializers.CharField(max_length=500)
    template = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    label = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    consent_given = serializers.BooleanField()


class DeviceScanSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=MemberCredential.Kind.choices)
    code = serializers.CharField(max_length=500)
    override_reason = serializers.CharField(max_length=255, required=False, allow_blank=True)


class HolidaySerializer(serializers.ModelSerializer):
    class Meta:
        model = Holiday
        fields = ["id", "date", "name", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the holiday name.")
        return name


class StreakBadgeSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()
    awarded_at = serializers.DateTimeField()


class StreakSerializer(serializers.Serializer):
    current_streak = serializers.IntegerField()
    longest_streak = serializers.IntegerField()
    total_visits = serializers.IntegerField()
    rest_days = serializers.IntegerField()
    badges = StreakBadgeSerializer(many=True)
    greetings = CheckInGreetingSerializer(many=True)


class LeaderboardRowSerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    member = serializers.IntegerField()
    member_code = serializers.CharField()
    member_name = serializers.CharField()
    visits = serializers.IntegerField()


class LeaderboardSerializer(serializers.Serializer):
    month = serializers.CharField()
    rows = LeaderboardRowSerializer(many=True)
