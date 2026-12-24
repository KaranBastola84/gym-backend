from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.query_params import date_range_params, parse_date_param, parse_int_param

from . import selectors, services
from .models import Attendance
from .serializers import AttendanceSerializer, CheckInResponseSerializer, CheckInSerializer

ATTENDANCE_Parameters = [
    OpenApiParameter("member", int, description="Only visits of this member id."),
    OpenApiParameter("date", str, description="Only visits on this date (YYYY-MM-DD)."),
    OpenApiParameter("date_from", str, description="Inclusive start date (YYYY-MM-DD)."),
    OpenApiParameter("date_to", str, description="Inclusive end date (YYYY-MM-DD)."),
    OpenApiParameter(
        "method", str, enum=list(Attendance.Method.values), description="Only this method."
    ),
    OpenApiParameter("search", str, description="Match member name, phone or code."),
]


@extend_schema(tags=["Attendance"])
@extend_schema_view(
    list=extend_schema(
        summary="List attendance",
        description="Visits of the signed-in user's gym (FR-27).",
        parameters=ATTENDANCE_Parameters,
    ),
    retrieve=extend_schema(summary="Get one attendance record"),
    check_in=extend_schema(
        summary="Check a member in",
        description=(
            "Find the member by id, code, phone or name. Returns warnings for expired "
            "membership or dues, and keeps one visit per day (FR-25, FR-26, FR-66)."
        ),
        request=CheckInSerializer,
        responses={200: CheckInResponseSerializer, 201: CheckInResponseSerializer},
    ),
    check_out=extend_schema(
        summary="Check a member out",
        request=None,
        responses=AttendanceSerializer,
    ),
)
class AttendanceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = AttendanceSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        tenant = getattr(self.request.user, "tenant", None)
        if self.action == "retrieve":
            return selectors.list_attendance(tenant=tenant)
        params = self.request.query_params
        date_from, date_to = date_range_params(params)
        return selectors.list_attendance(
            tenant=tenant,
            member_id=parse_int_param(params.get("member"), "member"),
            date=parse_date_param(params.get("date"), "date"),
            date_from=date_from,
            date_to=date_to,
            method=params.get("method"),
            search=params.get("search"),
        )

    @extend_schema(
        request=CheckInSerializer,
        responses={200: CheckInResponseSerializer, 201: CheckInResponseSerializer},
    )
    @action(detail=False, methods=["post"], url_path="check-in")
    def check_in(self, request):
        serializer = CheckInSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        attendance, created, warnings = services.check_in_member(
            member=data["resolved_member"],
            user=request.user,
            method=data.get("method", Attendance.Method.MANUAL),
            override_reason=data.get("override_reason", ""),
        )
        body = {
            "attendance": attendance,
            "already_checked_in": not created,
            "warnings": warnings,
        }
        return Response(
            CheckInResponseSerializer(body).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @extend_schema(request=None, responses=AttendanceSerializer)
    @action(detail=True, methods=["post"], url_path="check-out")
    def check_out(self, request, pk=None):
        attendance = services.check_out_member(attendance=self.get_object(), user=request.user)
        return Response(AttendanceSerializer(attendance).data)
