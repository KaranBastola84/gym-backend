from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.query_params import parse_int_param
from gym_settings.services import get_settings

from . import selectors, services
from .serializers import (
    MembershipCancelSerializer,
    MembershipCreateSerializer,
    MembershipDetailSerializer,
    MembershipFreezeSerializer,
    MembershipListSerializer,
    MembershipPlanActionSerializer,
)

LIST_Parameters = [
    OpenApiParameter("member", int, description="Only memberships of this member id."),
    OpenApiParameter(
        "status",
        str,
        enum=list(selectors.STATUS_CHOICES),
        default="all",
        description="Filter by current status.",
    ),
    OpenApiParameter("search", str, description="Match member name, phone or code."),
]
EXPIRING_Parameters = [
    OpenApiParameter(
        "days",
        int,
        description="Days from today. Defaults to the gym setting expiring_days.",
    ),
]


@extend_schema(tags=["Memberships"])
@extend_schema_view(
    list=extend_schema(
        summary="List memberships",
        description=("Memberships of the signed-in user's gym with their current status (FR-16)."),
        parameters=LIST_Parameters,
    ),
    retrieve=extend_schema(summary="Get one membership"),
    create=extend_schema(
        summary="Assign a plan to a member",
        description="Creates the membership and its invoice (FR-14, FR-18).",
    ),
    renew=extend_schema(
        summary="Renew a membership",
        description=(
            "Starts the day after the old expiry (also in grace), or today when late (FR-15)."
        ),
    ),
    upgrade=extend_schema(
        summary="Upgrade a membership",
        description="Switches plan today and credits the value of unused days (FR-15).",
    ),
    freeze=extend_schema(
        summary="Freeze a membership",
        description="Freezes until a date and extends the expiry by the frozen days (FR-17).",
    ),
    unfreeze=extend_schema(
        summary="Unfreeze a membership",
        description="Ends the freeze early and removes the unused frozen days from the expiry.",
    ),
    cancel=extend_schema(
        summary="Cancel a membership",
        description="Cancels with a reason. No automatic refund; dues stay payable (FR-15).",
    ),
    expiring=extend_schema(
        summary="List memberships expiring soon",
        description="Memberships that expire in the next days (FR-38).",
        parameters=EXPIRING_Parameters,
    ),
)
class MembershipViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Memberships of the signed-in user's gym. Staff and admins share these actions."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def _gym_settings(self):
        if not hasattr(self, "_cached_gym_settings"):
            tenant = getattr(self.request.user, "tenant", None)
            self._cached_gym_settings = get_settings(tenant=tenant) if tenant is not None else None
        return self._cached_gym_settings

    def get_serializer_context(self):
        context = super().get_serializer_context()
        settings = self._gym_settings()
        context.update(
            {
                "today": timezone.localdate(),
                "expiring_days": settings.expiring_days if settings else 7,
                "grace_days": settings.grace_days if settings else 0,
            }
        )
        return context

    def get_queryset(self):
        tenant = getattr(self.request.user, "tenant", None)
        params = self.request.query_params
        context = self.get_serializer_context()
        if self.action == "retrieve":
            return selectors.list_memberships(tenant=tenant)
        return selectors.list_memberships(
            tenant=tenant,
            status=params.get("status", "all"),
            member_id=parse_int_param(params.get("member"), "member"),
            search=params.get("search"),
            today=context["today"],
            expiring_days=context["expiring_days"],
            grace_days=context["grace_days"],
        )

    def get_serializer_class(self):
        if self.action == "list":
            return MembershipListSerializer
        if self.action == "create":
            return MembershipCreateSerializer
        if self.action in ("renew", "upgrade"):
            return MembershipPlanActionSerializer
        if self.action == "freeze":
            return MembershipFreezeSerializer
        if self.action == "cancel":
            return MembershipCancelSerializer
        return MembershipDetailSerializer

    @extend_schema(request=MembershipCreateSerializer, responses={201: MembershipDetailSerializer})
    def create(self, request, *args, **kwargs):
        serializer = MembershipCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        membership = services.assign_membership(
            member=data["member"],
            plan=data["plan"],
            start_date=data.get("start_date"),
            user=request.user,
            **serializer.discount_kwargs(),
        )
        return Response(
            MembershipDetailSerializer(membership, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=MembershipPlanActionSerializer,
        responses={201: MembershipDetailSerializer},
    )
    @action(detail=True, methods=["post"])
    def renew(self, request, pk=None):
        serializer = MembershipPlanActionSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        membership = services.renew_membership(
            membership=self.get_object(),
            plan=serializer.validated_data["plan"],
            user=request.user,
            **serializer.discount_kwargs(),
        )
        return Response(
            MembershipDetailSerializer(membership, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=MembershipPlanActionSerializer,
        responses={201: MembershipDetailSerializer},
    )
    @action(detail=True, methods=["post"])
    def upgrade(self, request, pk=None):
        serializer = MembershipPlanActionSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        membership = services.upgrade_membership(
            membership=self.get_object(),
            plan=serializer.validated_data["plan"],
            user=request.user,
            **serializer.discount_kwargs(),
        )
        return Response(
            MembershipDetailSerializer(membership, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(request=MembershipCancelSerializer, responses=MembershipDetailSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        serializer = MembershipCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = services.cancel_membership(
            membership=self.get_object(),
            reason=serializer.validated_data["reason"],
            user=request.user,
        )
        return Response(
            MembershipDetailSerializer(membership, context=self.get_serializer_context()).data
        )

    @extend_schema(request=MembershipFreezeSerializer, responses=MembershipDetailSerializer)
    @action(detail=True, methods=["post"])
    def freeze(self, request, pk=None):
        serializer = MembershipFreezeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = services.freeze_membership(
            membership=self.get_object(),
            until=serializer.validated_data["until"],
            user=request.user,
        )
        return Response(
            MembershipDetailSerializer(membership, context=self.get_serializer_context()).data
        )

    @extend_schema(request=None, responses=MembershipDetailSerializer)
    @action(detail=True, methods=["post"])
    def unfreeze(self, request, pk=None):
        membership = services.unfreeze_membership(
            membership=self.get_object(), user=request.user
        )
        return Response(
            MembershipDetailSerializer(membership, context=self.get_serializer_context()).data
        )

    @extend_schema(
        summary="List memberships expiring soon",
        parameters=EXPIRING_Parameters,
        responses=MembershipListSerializer(many=True),
    )
    @action(detail=False, methods=["get"])
    def expiring(self, request):
        tenant = getattr(request.user, "tenant", None)
        context = self.get_serializer_context()
        days = context["expiring_days"]
        raw_days = request.query_params.get("days")
        if raw_days is not None:
            try:
                parsed = int(raw_days)
            except ValueError:
                parsed = -1
            if parsed < 0:
                raise ValidationError({"days": "Enter a whole number of days, 0 or more."})
            days = parsed
        queryset = selectors.list_expiring(tenant=tenant, days=days, today=context["today"])
        page = self.paginate_queryset(queryset)
        serializer = MembershipListSerializer(
            page if page is not None else queryset,
            many=True,
            context=context,
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)
