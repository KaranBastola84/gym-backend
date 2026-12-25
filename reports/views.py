import csv
from decimal import Decimal, InvalidOperation

from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAdminRole
from core.query_params import parse_date_param
from core.tenancy import require_tenant

from . import selectors
from .serializers import (
    ActionListSerializer,
    DailyClosingSerializer,
    DailySummarySerializer,
    DashboardSerializer,
    InactiveMembersSerializer,
    ReminderLogSerializer,
    ReminderPreviewResponseSerializer,
    ReminderSendSerializer,
    ReportSummarySerializer,
    StaffActivitySerializer,
    UnusualActivitySerializer,
)

REPORT_Parameters = [
    OpenApiParameter("date_from", str, description="Inclusive start date (YYYY-MM-DD)."),
    OpenApiParameter("date_to", str, description="Inclusive end date (YYYY-MM-DD)."),
]


def _parse_date(value, field):
    if value in (None, ""):
        return None
    parsed = parse_date(value)
    if parsed is None:
        raise ValidationError({field: "Enter a valid date (YYYY-MM-DD)."})
    return parsed


@extend_schema(tags=["Dashboard"])
class DashboardView(APIView):
    """Counters for the signed-in user's gym (FR-37)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Get dashboard counters", responses=DashboardSerializer)
    def get(self, request):
        data = selectors.get_dashboard(
            tenant=require_tenant(request.user),
            user=request.user,
            today=timezone.localdate(),
        )
        return Response(DashboardSerializer(data).data)


@extend_schema(tags=["Reports"])
class ReportSummaryView(APIView):
    """Revenue, dues, members, renewals, attendance and expenses by date range (FR-40)."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Get report summary",
        description="Admins only. Dates default to today.",
        parameters=REPORT_Parameters,
        responses=ReportSummarySerializer,
    )
    def get(self, request):
        date_from = _parse_date(request.query_params.get("date_from"), "date_from")
        date_to = _parse_date(request.query_params.get("date_to"), "date_to")
        today = timezone.localdate()
        date_from = date_from or today
        date_to = date_to or date_from
        if date_from > date_to:
            raise ValidationError({"date_to": "End date must be on or after the start date."})
        data = selectors.get_report_summary(
            tenant=require_tenant(request.user), date_from=date_from, date_to=date_to
        )
        return Response(ReportSummarySerializer(data).data)


def _report_range(params):
    today = timezone.localdate()
    date_from = parse_date_param(params.get("date_from"), "date_from") or today
    date_to = parse_date_param(params.get("date_to"), "date_to") or date_from
    if date_from > date_to:
        raise ValidationError({"date_to": ["End date must be on or after the start date."]})
    return date_from, date_to


@extend_schema(tags=["Reports"])
class ReportExportView(APIView):
    """Download the report summary as CSV (FR-41). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Export report summary as CSV",
        parameters=REPORT_Parameters,
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request):
        date_from, date_to = _report_range(request.query_params)
        data = selectors.get_report_summary(
            tenant=require_tenant(request.user), date_from=date_from, date_to=date_to
        )
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="report-{date_from}-to-{date_to}.csv"'
        )
        writer = csv.writer(response)
        writer.writerow(["Report summary", f"{date_from} to {date_to}"])
        writer.writerow([])
        writer.writerow(["Metric", "Value"])
        for label, key in (
            ("Revenue", "revenue"),
            ("Refunds", "refunds"),
            ("Net revenue", "net_revenue"),
            ("Outstanding dues", "outstanding_dues"),
            ("Expenses", "expenses"),
            ("New members", "new_members"),
            ("Renewals", "renewals"),
            ("Check-ins", "attendance"),
        ):
            writer.writerow([label, data[key]])
        writer.writerow([])
        writer.writerow(["Payments by method", "Total"])
        for row in data["payments_by_method"]:
            writer.writerow([row["method"], row["total"]])
        writer.writerow([])
        writer.writerow(["Expenses by category", "Total"])
        for row in data["expenses_by_category"]:
            writer.writerow([row["category"], row["total"]])
        return response


@extend_schema(tags=["Reports"])
class StaffActivityView(APIView):
    """Per-staff collections, voids, refunds and check-in overrides (FR-49). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Get staff activity",
        parameters=REPORT_Parameters,
        responses=StaffActivitySerializer,
    )
    def get(self, request):
        date_from, date_to = _report_range(request.query_params)
        data = selectors.get_staff_activity(
            tenant=require_tenant(request.user), date_from=date_from, date_to=date_to
        )
        return Response(StaffActivitySerializer(data).data)


@extend_schema(tags=["Reports"])
class DailyClosingView(APIView):
    """Daily cash closing per staff member with optional counted cash check (FR-24, FR-71)."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Get daily cash closing",
        parameters=[
            OpenApiParameter(
                "date", str, description="Closing date (YYYY-MM-DD). Defaults to today."
            ),
            OpenApiParameter(
                "counted_cash",
                str,
                description="Cash counted in the drawer, to compare with recorded cash.",
            ),
        ],
        responses=DailyClosingSerializer,
    )
    def get(self, request):
        today = timezone.localdate()
        date = parse_date_param(request.query_params.get("date"), "date") or today
        raw_counted = request.query_params.get("counted_cash")
        counted = None
        if raw_counted not in (None, ""):
            try:
                counted = Decimal(str(raw_counted)).quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError):
                counted = None
                raise ValidationError(
                    {"counted_cash": ["Enter a valid amount."]}
                ) from None
            if counted < 0:
                raise ValidationError(
                    {"counted_cash": ["Counted cash cannot be negative."]}
                )
        data = selectors.get_daily_closing(
            tenant=require_tenant(request.user), date=date, counted_cash=counted
        )
        return Response(DailyClosingSerializer(data).data)


@extend_schema(tags=["Reports"])
class ActionListView(APIView):
    """Daily action list: dues, expiring memberships and members in grace (FR-70)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Get daily action list", responses=ActionListSerializer)
    def get(self, request):
        data = selectors.get_action_list(tenant=require_tenant(request.user))
        return Response(ActionListSerializer(data).data)


@extend_schema(tags=["Reports"])
class InactiveMembersView(APIView):
    """Active paying members with no visit in the last days (FR-69)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List inactive paying members",
        parameters=[
            OpenApiParameter(
                "days",
                int,
                description="Days without a visit. Defaults to the gym setting.",
            )
        ],
        responses=InactiveMembersSerializer,
    )
    def get(self, request):
        from core.query_params import parse_int_param
        from gym_settings.services import get_settings

        tenant = require_tenant(request.user)
        days = parse_int_param(request.query_params.get("days"), "days")
        if days is None:
            days = get_settings(tenant=tenant).inactive_days
        data = selectors.get_inactive_members(tenant=tenant, days=days)
        return Response(InactiveMembersSerializer(data).data)


@extend_schema(tags=["Reports"])
class UnusualActivityView(APIView):
    """Alerts for repeated failed logins and many voided payments (FR-50). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(summary="Get unusual activity alerts", responses=UnusualActivitySerializer)
    def get(self, request):
        data = selectors.get_unusual_activity(tenant=require_tenant(request.user))
        return Response(UnusualActivitySerializer(data).data)


@extend_schema(tags=["Reminders"])
class ReminderPreviewView(APIView):
    """List members who would get an expiry or due reminder (FR-39). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Preview reminder targets",
        parameters=[OpenApiParameter("kind", str, enum=["expiry", "due"])],
        responses=ReminderPreviewResponseSerializer,
    )
    def get(self, request):
        from . import reminders

        tenant = require_tenant(request.user)
        kind = request.query_params.get("kind") or None
        if kind not in (None, "expiry", "due"):
            raise ValidationError({"kind": ["Choose expiry or due."]})
        provider = reminders.reminder_provider_name()
        targets = [
            {
                "kind": target["kind"],
                "member": target["member"].id,
                "member_code": target["member"].member_code,
                "member_name": target["member"].full_name,
                "phone": target["member"].phone,
                "message": target["message"],
            }
            for target in reminders.build_targets(tenant=tenant, kind=kind)
        ]
        data = {"provider": provider, "is_mock": provider == "mock", "targets": targets}
        return Response(ReminderPreviewResponseSerializer(data).data)


@extend_schema(tags=["Reminders"])
class ReminderSendView(APIView):
    """Prepare reminders through the provider interface. Mock provider does not deliver (FR-39)."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Send reminders",
        request=ReminderSendSerializer,
        responses={201: ReminderLogSerializer(many=True)},
    )
    def post(self, request):
        from . import reminders

        serializer = ReminderSendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        logs = reminders.send_reminders(
            tenant=require_tenant(request.user),
            user=request.user,
            channel=serializer.validated_data["channel"],
            kind=serializer.validated_data.get("kind"),
        )
        rows = [
            {
                "id": log.id,
                "member": log.member_id,
                "member_name": log.member.full_name,
                "kind": log.kind,
                "channel": log.channel,
                "recipient": log.recipient,
                "message": log.message,
                "status": log.status,
                "provider": log.provider,
                "created_at": log.created_at,
            }
            for log in logs
        ]
        return Response(ReminderLogSerializer(rows, many=True).data, status=201)


@extend_schema(tags=["Reminders"])
class ReminderLogListView(APIView):
    """Recent reminder logs. Admins only (FR-39)."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(summary="List reminder logs", responses=ReminderLogSerializer(many=True))
    def get(self, request):
        from .models import ReminderLog

        logs = (
            ReminderLog.all_objects.filter(tenant=require_tenant(request.user))
            .select_related("member")
            .order_by("-created_at", "-id")[:100]
        )
        rows = [
            {
                "id": log.id,
                "member": log.member_id,
                "member_name": log.member.full_name,
                "kind": log.kind,
                "channel": log.channel,
                "recipient": log.recipient,
                "message": log.message,
                "status": log.status,
                "provider": log.provider,
                "created_at": log.created_at,
            }
            for log in logs
        ]
        return Response(ReminderLogSerializer(rows, many=True).data)


@extend_schema(tags=["Reports"])
class DailySummaryView(APIView):
    """Owner daily summary of collections, check-ins, refunds and expenses (FR-73). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Get the daily owner summary",
        parameters=[OpenApiParameter("date", str, description="Day as YYYY-MM-DD.")],
        responses=DailySummarySerializer,
    )
    def get(self, request):
        from . import reminders

        date = parse_date_param(request.query_params.get("date"), "date") or timezone.localdate()
        data = reminders.daily_summary(tenant=require_tenant(request.user), date=date)
        return Response(DailySummarySerializer(data).data)
