import mimetypes

from django.http import FileResponse, Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from attendance.serializers import StreakSerializer
from attendance.services import member_streak_summary
from core.exceptions import DomainError
from trainers.services import assign_trainer

from . import selectors, services
from .serializers import (
    MemberCreateResponseSerializer,
    MemberCreateSerializer,
    MemberDetailSerializer,
    MemberListSerializer,
    MemberProfileSerializer,
    MemberTrainerSerializer,
    MemberUpdateSerializer,
)

SEARCH_Parameter = OpenApiParameter(
    "search",
    str,
    description="Match name, phone or member code.",
)
STATUS_Parameter = OpenApiParameter(
    "status",
    str,
    enum=list(selectors.STATUS_CHOICES),
    default="active",
    description="Which members to list. Detail and archive work on any status.",
)


@extend_schema(tags=["Members"])
@extend_schema_view(
    list=extend_schema(
        summary="List members",
        description="Members of the signed-in user's gym. Archived members are hidden by default.",
        parameters=[SEARCH_Parameter, STATUS_Parameter],
    ),
    retrieve=extend_schema(
        summary="Get one member",
        description="Returns the member with any status, including archived.",
    ),
    create=extend_schema(summary="Register a member"),
    partial_update=extend_schema(summary="Edit a member"),
    archive=extend_schema(summary="Archive a member"),
    profile=extend_schema(
        summary="Get member profile",
        description=(
            "Member details with current membership, membership history, dues, "
            "invoices and the latest 20 payments and visits (FR-09)."
        ),
        responses=MemberProfileSerializer,
    ),
)
class MemberViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Members of the signed-in user's gym. Staff and admins share these actions."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        status_filter = self.request.query_params.get("status", "active")
        if self.action in ("retrieve", "profile", "photo", "assign_trainer", "streak"):
            status_filter = "all"
        if status_filter not in selectors.STATUS_CHOICES:
            status_filter = "active"
        return selectors.list_members(
            tenant=getattr(self.request.user, "tenant", None),
            search=self.request.query_params.get("search"),
            status=status_filter,
        )

    def get_serializer_class(self):
        if self.action == "list":
            return MemberListSerializer
        if self.action == "retrieve":
            return MemberDetailSerializer
        return MemberCreateSerializer

    @extend_schema(
        request=MemberCreateSerializer,
        responses={201: MemberCreateResponseSerializer},
    )
    def create(self, request, *args, **kwargs):
        serializer = MemberCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = services.register_member(data=serializer.validated_data, user=request.user)
        warning = services.duplicate_phone_warning(
            tenant=member.tenant, phone=member.phone, exclude_member_id=member.pk
        )
        response = MemberCreateResponseSerializer(member, context={"warning": warning})
        return Response(response.data, status=status.HTTP_201_CREATED)

    @extend_schema(request=MemberUpdateSerializer, responses=MemberDetailSerializer)
    def partial_update(self, request, *args, **kwargs):
        member = self.get_object()
        serializer = MemberUpdateSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        member = services.update_member(member=member, data=serializer.validated_data)
        return Response(MemberDetailSerializer(member).data)

    @extend_schema(request=None, responses=MemberDetailSerializer)
    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        member = services.archive_member(member=self.get_object())
        return Response(MemberDetailSerializer(member).data)

    @extend_schema(responses=MemberProfileSerializer)
    @action(detail=True, methods=["get"])
    def profile(self, request, pk=None):
        member = self.get_object()
        return Response(MemberProfileSerializer(member).data)

    @extend_schema(
        summary="Download a member photo",
        responses={200: {"type": "string", "format": "binary"}},
    )
    @action(detail=True, methods=["get"])
    def photo(self, request, pk=None):
        """Serve the photo only to signed-in staff of the same gym (NFR-04)."""
        member = self.get_object()
        if not member.photo:
            raise Http404
        content_type, _ = mimetypes.guess_type(member.photo.name)
        response = FileResponse(
            member.photo.open("rb"),
            content_type=content_type or "application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = "inline"
        return response


    @extend_schema(
        summary="Assign or clear a personal trainer",
        description="Pass trainer id, or null to clear (FR-31).",
        request=MemberTrainerSerializer,
        responses=MemberDetailSerializer,
    )
    @action(detail=True, methods=["post"], url_path="trainer")
    def assign_trainer(self, request, pk=None):
        from trainers.models import Trainer

        member = self.get_object()
        serializer = MemberTrainerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trainer_id = serializer.validated_data["trainer"]
        trainer = None
        if trainer_id is not None:
            trainer = Trainer.all_objects.filter(
                pk=trainer_id, tenant=member.tenant
            ).first()
            if trainer is None:
                raise DomainError("Trainer not found.", code="trainer_not_found")
        member = assign_trainer(member=member, trainer=trainer, user=request.user)
        member = self.get_queryset().get(pk=member.pk)
        return Response(MemberDetailSerializer(member).data)


    @extend_schema(
        summary="Get a member's streak, badges and greetings",
        description=(
            "Current and longest visit streak, milestone badges and today's greetings "
            "(FR-74, FR-75, FR-77)."
        ),
        responses=StreakSerializer,
    )
    @action(detail=True, methods=["get"])
    def streak(self, request, pk=None):
        member = self.get_object()
        summary = member_streak_summary(member=member)
        return Response(StreakSerializer(summary).data)
