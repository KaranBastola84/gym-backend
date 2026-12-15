from rest_framework import serializers

from . import selectors
from .models import Attendance


class AttendanceSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source='member.full_name', read_only=True)
    member_code = serializers.CharField(source='member.member_code', read_only=True)
    recorded_by_username = serializers.CharField(
        source='recorded_by.username', read_only=True
    )

    class Meta:
        model = Attendance
        fields = [
            'id',
            'member',
            'member_name',
            'member_code',
            'date',
            'check_in_at',
            'check_out_at',
            'method',
            'override_reason',
            'recorded_by',
            'recorded_by_username',
            'created_at',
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
    override_reason = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )

    def validate(self, attrs):
        lookups = [
            attrs.get('member'),
            attrs.get('member_code'),
            attrs.get('phone'),
            attrs.get('name'),
        ]
        if sum(1 for value in lookups if value) != 1:
            raise serializers.ValidationError(
                'Give exactly one of member, member_code, phone or name.'
            )
        request = self.context['request']
        attrs['resolved_member'] = selectors.resolve_member(
            tenant=request.user.tenant,
            member_id=attrs.get('member'),
            member_code=attrs.get('member_code'),
            phone=attrs.get('phone'),
            name=attrs.get('name'),
        )
        return attrs


class CheckInResponseSerializer(serializers.Serializer):
    attendance = AttendanceSerializer()
    already_checked_in = serializers.BooleanField()
    warnings = CheckInWarningSerializer(many=True)
