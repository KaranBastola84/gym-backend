import re

from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from attendance.selectors import list_member_attendance
from attendance.serializers import AttendanceSerializer
from gym_settings.services import get_settings
from memberships.selectors import (
    effective_status,
    get_member_membership_status,
    list_member_memberships,
)
from payments.selectors import get_member_balance, list_invoices, list_payments
from payments.serializers import InvoiceListSerializer, PaymentListSerializer

from .models import Member


class MemberListSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)

    class Meta:
        model = Member
        fields = ["id", "member_code", "full_name", "phone", "status"]
        read_only_fields = fields


class MemberDetailSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)
    photo_url = serializers.SerializerMethodField()
    trainer_name = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_trainer_name(self, obj):
        return obj.trainer.full_name if obj.trainer_id else None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_photo_url(self, obj):
        if not obj.photo:
            return None
        return f"/api/members/{obj.pk}/photo/"

    class Meta:
        model = Member
        fields = [
            "id",
            "member_code",
            "full_name",
            "phone",
            "address",
            "date_of_birth",
            "gender",
            "emergency_contact_name",
            "emergency_contact_phone",
            "join_date",
            "health_notes",
            "photo_url",
            "photo_consent",
            "waiver_signed",
            "waiver_signed_at",
            "leaderboard_opt_out",
            "trainer",
            "trainer_name",
            "status",
            "archived_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class DuplicatePhoneWarningSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    matches = MemberListSerializer(many=True)


class MemberCreateResponseSerializer(MemberDetailSerializer):
    warning = serializers.SerializerMethodField()

    class Meta(MemberDetailSerializer.Meta):
        fields = [*MemberDetailSerializer.Meta.fields, "warning"]
        read_only_fields = fields

    @extend_schema_field(DuplicatePhoneWarningSerializer(allow_null=True))
    def get_warning(self, obj):
        warning = self.context.get("warning")
        if warning is None:
            return None
        return DuplicatePhoneWarningSerializer(warning).data


MAX_PHOTO_BYTES = 2 * 1024 * 1024
PHOTO_SIGNATURES = (
    ("image/jpeg", b"\xff\xd8\xff"),
    ("image/png", b"\x89PNG\r\n\x1a\n"),
)


def validate_photo_file(value):
    """Check photo type, signature and size (security category 12; FR-11)."""
    if value.size > MAX_PHOTO_BYTES:
        raise serializers.ValidationError("Photo must be 2 MB or smaller.")
    content_type = getattr(value, "content_type", "")
    if content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise serializers.ValidationError("Photo must be a JPEG, PNG or WebP image.")
    value.seek(0)
    head = value.read(16)
    value.seek(0)
    is_webp = head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    matches = any(head.startswith(sig) for _, sig in PHOTO_SIGNATURES) or is_webp
    if not matches:
        raise serializers.ValidationError("The file is not a valid image.")
    return value


class MemberCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Member
        fields = [
            "full_name",
            "phone",
            "address",
            "date_of_birth",
            "gender",
            "emergency_contact_name",
            "emergency_contact_phone",
            "join_date",
            "health_notes",
            "photo",
            "photo_consent",
            "waiver_signed",
            "leaderboard_opt_out",
        ]
        extra_kwargs = {"join_date": {"required": False}}

    def validate_photo(self, value):
        return validate_photo_file(value)

    def validate_health_notes(self, value):
        if len(value) > 5000:
            raise serializers.ValidationError("Health notes must be 5000 characters or fewer.")
        return value

    def validate_full_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the full name (at least 2 characters).")
        return name

    def validate_phone(self, value):
        phone = value.strip()
        digits = re.sub(r"[\s\-()+]", "", phone)
        if not re.fullmatch(r"\d{7,15}", digits):
            raise serializers.ValidationError(
                "Enter a valid phone number (7 to 15 digits)."
            )
        return phone

    def validate_join_date(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError("Join date cannot be in the future.")
        return value

    def validate_date_of_birth(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError("Date of birth cannot be in the future.")
        return value


class MemberUpdateSerializer(MemberCreateSerializer):
    pass


def _membership_data(membership, info):
    return {
        "id": membership.id,
        "plan": membership.plan_id,
        "plan_name": membership.plan.name,
        "start_date": membership.start_date,
        "expiry_date": membership.expiry_date,
        "status": info["status"],
        "in_grace": info["in_grace"],
        "grace_days_left": info["grace_days_left"],
        "frozen_from": membership.frozen_from,
        "frozen_until": membership.frozen_until,
        "cancel_reason": membership.cancel_reason,
    }


class MemberProfileSerializer(serializers.Serializer):
    """Member with membership, payment and attendance history (FR-09)."""

    def to_representation(self, member):
        settings = get_settings(tenant=member.tenant)
        today = timezone.localdate()
        current, current_info = get_member_membership_status(
            member=member,
            today=today,
            expiring_days=settings.expiring_days,
            grace_days=settings.grace_days,
        )
        memberships = []
        for membership in list_member_memberships(member=member):
            info = effective_status(
                membership,
                today=today,
                expiring_days=settings.expiring_days,
                grace_days=settings.grace_days,
            )
            memberships.append(_membership_data(membership, info))
        invoices = list_invoices(tenant=member.tenant, member_id=member.id)
        payments = list_payments(tenant=member.tenant, member_id=member.id)[:20]
        attendance = list_member_attendance(member=member)[:20]
        return {
            "member": MemberDetailSerializer(member).data,
            "current_membership": (_membership_data(current, current_info) if current else None),
            "memberships": memberships,
            "dues": str(get_member_balance(member=member)),
            "invoices": InvoiceListSerializer(invoices, many=True).data,
            "payments": PaymentListSerializer(payments, many=True).data,
            "attendance": AttendanceSerializer(attendance, many=True).data,
        }


class MemberTrainerSerializer(serializers.Serializer):
    trainer = serializers.IntegerField(required=True, allow_null=True)
