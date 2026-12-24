from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from members.models import Member
from plans.models import Plan

from . import selectors
from .models import Membership


class MembershipStatusMixin:
    def _status_info(self, obj):
        return selectors.effective_status(
            obj,
            today=self.context["today"],
            expiring_days=self.context["expiring_days"],
            grace_days=self.context["grace_days"],
        )

    @extend_schema_field(serializers.CharField)
    def get_status(self, obj):
        return self._status_info(obj)["status"]


class MembershipListSerializer(MembershipStatusMixin, serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    member_code = serializers.CharField(source="member.member_code", read_only=True)
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = [
            "id",
            "member",
            "member_name",
            "member_code",
            "plan",
            "plan_name",
            "start_date",
            "expiry_date",
            "status",
        ]
        read_only_fields = fields


class MembershipDetailSerializer(MembershipStatusMixin, serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    member_code = serializers.CharField(source="member.member_code", read_only=True)
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    status = serializers.SerializerMethodField()
    in_grace = serializers.SerializerMethodField()
    grace_days_left = serializers.SerializerMethodField()
    invoice = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = [
            "id",
            "member",
            "member_name",
            "member_code",
            "plan",
            "plan_name",
            "start_date",
            "expiry_date",
            "status",
            "in_grace",
            "grace_days_left",
            "frozen_from",
            "frozen_until",
            "cancelled_at",
            "cancel_reason",
            "invoice",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.BooleanField)
    def get_in_grace(self, obj):
        return self._status_info(obj)["in_grace"]

    @extend_schema_field(serializers.IntegerField)
    def get_grace_days_left(self, obj):
        return self._status_info(obj)["grace_days_left"]

    @extend_schema_field(serializers.DictField())
    def get_invoice(self, obj):
        invoice = self.context.get("invoice")
        if invoice is None or invoice.membership_id != obj.pk:
            from payments.selectors import get_membership_invoice

            invoice = get_membership_invoice(membership=obj)
        if invoice is None:
            return None
        return {
            "id": invoice.id,
            "number": invoice.number,
            "invoice_type": invoice.invoice_type,
            "plan_price": str(invoice.plan_price),
            "admission_fee": str(invoice.admission_fee),
            "credit_amount": str(invoice.credit_amount),
            "total": str(invoice.total),
            "amount_paid": str(invoice.amount_paid),
            "waived_amount": str(invoice.waived_amount),
            "balance": str(invoice.balance),
        }


class MembershipCreateSerializer(serializers.Serializer):
    member = serializers.PrimaryKeyRelatedField(queryset=Member.all_objects.all())
    plan = serializers.PrimaryKeyRelatedField(queryset=Plan.all_objects.all())
    start_date = serializers.DateField(required=False)

    def _check_tenant(self, value):
        request = self.context.get("request")
        if request is not None and value.tenant_id != request.user.tenant_id:
            raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value

    def validate_member(self, value):
        return self._check_tenant(value)

    def validate_plan(self, value):
        return self._check_tenant(value)


class MembershipPlanActionSerializer(serializers.Serializer):
    plan = serializers.PrimaryKeyRelatedField(queryset=Plan.all_objects.all())

    def validate_plan(self, value):
        request = self.context.get("request")
        if request is not None and value.tenant_id != request.user.tenant_id:
            raise serializers.ValidationError("Invalid pk - object does not exist.")
        return value


class MembershipFreezeSerializer(serializers.Serializer):
    until = serializers.DateField()


class MembershipCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)

    def validate_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("This field may not be blank.")
        return value.strip()
