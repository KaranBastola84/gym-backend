from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAdminRole
from core.tenancy import require_tenant

from . import selectors
from .serializers import DashboardSerializer, ReportSummarySerializer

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
