from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.exceptions import DomainError
from core.permissions import IsAdminRole
from core.query_params import date_range_params, parse_date_param, parse_int_param
from core.tenancy import require_tenant
from members.models import Member

from . import selectors, services
from .models import Attendance, Holiday, MemberCredential
from .serializers import (
    AttendanceSerializer,
    CheckInResponseSerializer,
    CheckInSerializer,
    DeviceScanSerializer,
    GroupCheckInResponseSerializer,
    GroupCheckInSerializer,
    GroupCreateSerializer,
    GroupMemberAddSerializer,
    GroupSerializer,
    GroupUpdateSerializer,
    HolidaySerializer,
    LeaderboardSerializer,
    MemberCredentialCreateSerializer,
    MemberCredentialSerializer,
    StaffAttendanceCheckInResponseSerializer,
    StaffAttendanceCreateSerializer,
    StaffAttendanceSerializer,
)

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
        member = data["resolved_member"]
        body = {
            "attendance": attendance,
            "already_checked_in": not created,
            "warnings": warnings,
            "greetings": services.check_in_greetings(member=member, today=attendance.date),
            "badges_earned": [
                {"code": badge.code, "label": badge.label}
                for badge in services.member_badges(member=member)
            ],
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


@extend_schema(tags=["Attendance"])
class StaffAttendanceViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    """Staff check-in and check-out records (FR-29). Staff and admins."""

    permission_classes = [IsAuthenticated]
    serializer_class = StaffAttendanceSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        params = self.request.query_params
        date_from, date_to = date_range_params(params)
        return selectors.list_staff_attendance(
            tenant=getattr(self.request.user, "tenant", None),
            user_id=parse_int_param(params.get("user"), "user"),
            date=parse_date_param(params.get("date"), "date"),
            date_from=date_from,
            date_to=date_to,
        )

    @extend_schema(
        summary="Record a staff check-in",
        request=StaffAttendanceCreateSerializer,
        responses={201: StaffAttendanceCheckInResponseSerializer},
    )
    def create(self, request):
        serializer = StaffAttendanceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        target = request.user
        if data.get("user") and data["user"] != request.user.id:
            if not request.user.is_admin:
                raise PermissionDenied("Only admins can check in another staff member.")
            from accounts.models import User

            target = (
                User.objects.filter(pk=data["user"], tenant=request.user.tenant).first()
            )
            if target is None:
                raise DomainError("Staff member not found.", code="staff_not_found")
        record, created = services.staff_check_in(
            actor=request.user, target=target, note=data.get("note", "")
        )
        body = {"attendance": record, "already_checked_in": not created}
        return Response(
            StaffAttendanceCheckInResponseSerializer(body).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @extend_schema(
        summary="Record a staff check-out",
        request=None,
        responses=StaffAttendanceSerializer,
    )
    @action(detail=True, methods=["post"], url_path="check-out")
    def check_out(self, request, pk=None):
        record = services.staff_check_out(record=self.get_object(), actor=request.user)
        return Response(StaffAttendanceSerializer(record).data)


@extend_schema(tags=["Attendance"])
class GroupViewSet(viewsets.GenericViewSet):
    """Member groups and group check-in (FR-67, FR-68). Staff and admins."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        tenant = getattr(self.request.user, "tenant", None)
        active_only = self.request.query_params.get("active") == "1"
        return selectors.list_groups(tenant=tenant, active_only=active_only)

    def get_serializer_class(self):
        return GroupSerializer

    @extend_schema(summary="List groups", responses=GroupSerializer(many=True))
    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        serializer = GroupSerializer(page, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @extend_schema(summary="Create a group", request=GroupCreateSerializer)
    def create(self, request):
        serializer = GroupCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = services.create_group(data=serializer.validated_data, user=request.user)
        return Response(GroupSerializer(group).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary="Get one group", responses=GroupSerializer)
    def retrieve(self, request, pk=None):
        return Response(GroupSerializer(self.get_object()).data)

    @extend_schema(summary="Edit a group", request=GroupUpdateSerializer)
    def partial_update(self, request, pk=None):
        serializer = GroupUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = services.update_group(group=self.get_object(), data=serializer.validated_data)
        return Response(GroupSerializer(group).data)

    @extend_schema(
        summary="Add a member to a group",
        request=GroupMemberAddSerializer,
        responses={201: GroupSerializer},
    )
    @action(detail=True, methods=["post"], url_path="members")
    def add_member(self, request, pk=None):
        group = self.get_object()
        serializer = GroupMemberAddSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        services.add_group_member(group=group, member=serializer.validated_data["member"])
        return Response(GroupSerializer(group).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Remove a member from a group",
        responses={200: GroupSerializer},
    )
    @action(detail=True, methods=["delete"], url_path=r"members/(?P<member_id>\d+)")
    def remove_member(self, request, pk=None, member_id=None):
        group = self.get_object()
        member = Member.all_objects.filter(
            pk=member_id, tenant=group.tenant
        ).first()
        if member is None:
            raise DomainError("Member not found in this group.", code="group_member_not_found")
        services.remove_group_member(group=group, member=member)
        return Response(GroupSerializer(group).data)

    @extend_schema(
        summary="Check in all members of a group",
        description="One visit per member per day. Each member result is returned (FR-68).",
        request=GroupCheckInSerializer,
        responses=GroupCheckInResponseSerializer,
    )
    @action(detail=True, methods=["post"], url_path="check-in")
    def check_in(self, request, pk=None):
        group = self.get_object()
        serializer = GroupCheckInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        results = services.group_check_in(
            group=group,
            user=request.user,
            override_reason=data.get("override_reason", ""),
            method=data.get("method", Attendance.Method.MANUAL),
        )
        body = {
            "group": group.id,
            "group_name": group.name,
            "checked_in": sum(1 for row in results if row["status"] == "checked_in"),
            "already_checked_in": sum(
                1 for row in results if row["status"] == "already_checked_in"
            ),
            "skipped": sum(1 for row in results if row["status"] == "skipped"),
            "results": results,
        }
        return Response(GroupCheckInResponseSerializer(body).data)


@extend_schema(tags=["Attendance"])
@extend_schema_view(
    list=extend_schema(
        summary="List member credentials",
        parameters=[
            OpenApiParameter("member", int, description="Only credentials of this member id."),
            OpenApiParameter("kind", str, enum=list(MemberCredential.Kind.values)),
        ],
    ),
    retrieve=extend_schema(summary="Get one credential (template is never returned)"),
    create=extend_schema(
        summary="Enrol or replace a fingerprint or card",
        description="Consent is required. Stores the template encrypted (FR-57, FR-58).",
        request=MemberCredentialCreateSerializer,
        responses={201: MemberCredentialSerializer},
    ),
    remove=extend_schema(summary="Remove a credential", request=None),
)
class MemberCredentialViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        params = self.request.query_params
        tenant = getattr(self.request.user, "tenant", None)
        queryset = MemberCredential.all_objects.filter(tenant=tenant).select_related(
            "member", "enrolled_by"
        )
        if self.action == "retrieve":
            return queryset
        member_id = parse_int_param(params.get("member"), "member")
        if member_id:
            queryset = queryset.filter(member_id=member_id)
        if params.get("kind"):
            queryset = queryset.filter(kind=params.get("kind"))
        if self.action == "list" and params.get("include_inactive") != "1":
            queryset = queryset.filter(is_active=True)
        return queryset.order_by("-created_at", "-id")

    serializer_class = MemberCredentialSerializer

    @extend_schema(
        request=MemberCredentialCreateSerializer,
        responses={201: MemberCredentialSerializer},
    )
    def create(self, request):
        serializer = MemberCredentialCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        member = Member.all_objects.filter(
            pk=data["member"], tenant=request.user.tenant
        ).first()
        if member is None:
            raise DomainError("Member not found.", code="member_not_found")
        credential = services.enrol_credential(
            member=member,
            kind=data["kind"],
            code=data["code"],
            user=request.user,
            label=data.get("label", ""),
            consent_given=data["consent_given"],
            template=data.get("template", ""),
        )
        return Response(
            MemberCredentialSerializer(credential).data, status=status.HTTP_201_CREATED
        )

    @extend_schema(request=None, responses=MemberCredentialSerializer)
    @action(detail=True, methods=["post"])
    def remove(self, request, pk=None):
        credential = services.remove_credential(
            credential=self.get_object(), user=request.user
        )
        return Response(MemberCredentialSerializer(credential).data)


@extend_schema(tags=["Attendance"])
class DeviceScanView(APIView):
    """Automatic check-in when a fingerprint or card is accepted at entry (FR-63)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Check in with a fingerprint or card credential",
        request=DeviceScanSerializer,
        responses={200: CheckInResponseSerializer, 201: CheckInResponseSerializer},
    )
    def post(self, request):
        serializer = DeviceScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        attendance, created, warnings = services.device_check_in(
            kind=data["kind"],
            code=data["code"],
            user=request.user,
            override_reason=data.get("override_reason", ""),
        )
        member = attendance.member
        body = {
            "attendance": attendance,
            "already_checked_in": not created,
            "warnings": warnings,
            "greetings": services.check_in_greetings(member=member, today=attendance.date),
            "badges_earned": [
                {"code": badge.code, "label": badge.label}
                for badge in services.member_badges(member=member)
            ],
        }
        return Response(
            CheckInResponseSerializer(body).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


@extend_schema(tags=["Attendance"])
class HolidayViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Gym holidays that do not break member streaks (FR-74). Admins manage them."""

    permission_classes = [IsAuthenticated, IsAdminRole]
    serializer_class = HolidaySerializer
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        tenant = getattr(self.request.user, "tenant", None)
        return Holiday.all_objects.filter(tenant=tenant).order_by("-date")

    def perform_create(self, serializer):
        tenant = require_tenant(self.request.user)
        if Holiday.all_objects.filter(
            tenant=tenant, date=serializer.validated_data["date"]
        ).exists():
            raise DomainError("A holiday already exists on this date.", code="holiday_exists")
        serializer.save(tenant=tenant)


@extend_schema(tags=["Attendance"])
class LeaderboardView(APIView):
    """Monthly visit leaderboard (FR-76). Staff and admins can view it."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get the monthly leaderboard",
        parameters=[
            OpenApiParameter("month", str, description="Month as YYYY-MM. Defaults to this month.")
        ],
        responses=LeaderboardSerializer,
    )
    def get(self, request):
        import calendar
        from datetime import date

        from rest_framework.exceptions import ValidationError

        from core.tenancy import require_tenant

        today = timezone.localdate()
        raw = request.query_params.get("month")
        if raw:
            try:
                year_text, month_text = raw.split("-")
                year, month = int(year_text), int(month_text)
                date(year, month, 1)
            except (ValueError, TypeError):
                raise ValidationError({"month": ["Enter a month as YYYY-MM."]}) from None
        else:
            year, month = today.year, today.month
        last_day = calendar.monthrange(year, month)[1]
        rows = selectors.get_leaderboard(
            tenant=require_tenant(request.user),
            date_from=date(year, month, 1),
            date_to=date(year, month, last_day),
        )
        return Response(
            LeaderboardSerializer({"month": f"{year:04d}-{month:02d}", "rows": rows}).data
        )
