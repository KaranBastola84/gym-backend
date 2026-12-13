from django.utils import timezone
from rest_framework import serializers

from .models import Member


class MemberListSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)

    class Meta:
        model = Member
        fields = ['id', 'member_code', 'full_name', 'phone', 'status']
        read_only_fields = fields


class MemberDetailSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)

    class Meta:
        model = Member
        fields = [
            'id',
            'member_code',
            'full_name',
            'phone',
            'address',
            'date_of_birth',
            'gender',
            'emergency_contact_name',
            'emergency_contact_phone',
            'join_date',
            'status',
            'archived_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class MemberCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Member
        fields = [
            'full_name',
            'phone',
            'address',
            'date_of_birth',
            'gender',
            'emergency_contact_name',
            'emergency_contact_phone',
            'join_date',
        ]
        extra_kwargs = {'join_date': {'required': False}}

    def validate_date_of_birth(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError('Date of birth cannot be in the future.')
        return value


class MemberUpdateSerializer(MemberCreateSerializer):
    pass
