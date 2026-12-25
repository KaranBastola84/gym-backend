from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.models import User
from core.permissions import IsSuperUser

from . import selectors, services
from .serializers import (
    GymAdminCreateSerializer,
    GymCreateSerializer,
    GymSerializer,
    PlatformUserSerializer,
)

GYM_SEARCH_Parameter = OpenApiParameter("search", str, description="Match gym name or slug.")
USER_Parameters = [
    OpenApiParameter("gym", int, description="Only accounts of this gym id."),
    OpenApiParameter(
        "role", str, enum=list(User.Role.values), description="Only accounts with this role."
    ),
    OpenApiParameter(
        "is_active",
        str,
        enum=["true", "false"],
        description="Only active or inactive accounts.",
    ),
    OpenApiParameter(
        "search",
        str,
        description="Match username, email, first name or last name.",
    ),
]


@extend_schema(tags=["Platform"])
@extend_schema_view(
    list=extend_schema(
        summary="List all gyms",
        description="Every gym on the platform. Platform owner only.",
        parameters=[GYM_SEARCH_Parameter],
    ),
    retrieve=extend_schema(summary="Get one gym"),
    create=extend_schema(
        summary="Create a gym",
        description="Creates the gym. Add its first admin with POST /admins/ next.",
    ),
    admins=extend_schema(
        summary="List or create the gym admin",
        description=(
            "GET lists the admins of this gym. POST creates one admin account in "
            "this gym, so it can log in and create the rest of its accounts."
        ),
        request=GymAdminCreateSerializer,
        responses={200: PlatformUserSerializer(many=True), 201: PlatformUserSerializer},
    ),
)
class PlatformGymViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """The platform owner (superuser) lists gyms and creates them.

    A new gym is useless until it has an admin, so the owner also creates that
    first admin here. There is no delete: a gym is deactivated later.
    """

    permission_classes = [IsAuthenticated, IsSuperUser]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return selectors.list_gyms(search=self.request.query_params.get("search"))

    def get_serializer_class(self):
        if self.action == "create":
            return GymCreateSerializer
        return GymSerializer

    @extend_schema(request=GymCreateSerializer, responses={201: GymSerializer})
    def create(self, request, *args, **kwargs):
        serializer = GymCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        gym = services.create_gym(data=serializer.validated_data)
        return Response(GymSerializer(gym).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get", "post"], url_path="admins")
    def admins(self, request, pk=None):
        gym = self.get_object()

        if request.method == "POST":
            serializer = GymAdminCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            user = services.create_gym_admin(
                gym=gym, data=serializer.validated_data, actor=request.user
            )
            return Response(PlatformUserSerializer(user).data, status=status.HTTP_201_CREATED)

        admins = self.paginate_queryset(selectors.list_gym_admins(gym=gym))
        serializer = PlatformUserSerializer(admins, many=True)
        return self.get_paginated_response(serializer.data)


@extend_schema(tags=["Platform"])
@extend_schema_view(
    list=extend_schema(
        summary="List every account",
        description="All accounts on all gyms, so the owner can see everyone.",
        parameters=USER_Parameters,
    ),
    retrieve=extend_schema(summary="Get one account"),
    deactivate=extend_schema(summary="Deactivate a gym account"),
    activate=extend_schema(summary="Activate a gym account"),
)
class PlatformUserViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    """Every account on the platform, so the owner can see all gyms at once.

    The owner can also deactivate and reactivate gym accounts, so a gym can
    never be permanently locked out of its own admin panel.
    """

    permission_classes = [IsAuthenticated, IsSuperUser]
    http_method_names = ["get", "post", "head", "options"]
    serializer_class = PlatformUserSerializer

    def get_queryset(self):
        params = self.request.query_params
        return selectors.list_users(
            gym_id=params.get("gym"),
            role=params.get("role"),
            is_active=params.get("is_active"),
            search=params.get("search"),
        )

    @extend_schema(request=None, responses=PlatformUserSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        user = services.deactivate_gym_user(user=self.get_object(), actor=request.user)
        return Response(PlatformUserSerializer(user).data)

    @extend_schema(request=None, responses=PlatformUserSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        user = services.activate_gym_user(user=self.get_object(), actor=request.user)
        return Response(PlatformUserSerializer(user).data)
