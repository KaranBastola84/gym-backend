from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
    extend_schema_view,
)
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import DefaultPagination
from core.permissions import IsAdminRole
from core.query_params import date_range_params
from core.throttling import LoginRateThrottle

from . import selectors, services
from .models import LoginActivity, User
from .serializers import (
    LoginActivitySerializer,
    LoginResponseSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetSerializer,
    StaffCreateSerializer,
    StaffSerializer,
    StaffUpdateSerializer,
    UserSerializer,
)

ROLE_Parameter = OpenApiParameter(
    "role",
    str,
    enum=list(User.Role.values),
    description="Only accounts with this role.",
)
ACTIVE_Parameter = OpenApiParameter(
    "is_active",
    str,
    enum=["true", "false"],
    description="Only active or inactive accounts.",
)
STAFF_SEARCH_Parameter = OpenApiParameter(
    "search",
    str,
    description="Match username, email, first name or last name.",
)
LOGIN_HISTORY_Parameters = [
    OpenApiParameter("username", str, description="Match username or tried identifier."),
    OpenApiParameter(
        "action",
        str,
        enum=list(LoginActivity.Action.values),
        description="Only this kind of activity.",
    ),
    OpenApiParameter("date_from", str, description="Inclusive start date (YYYY-MM-DD)."),
    OpenApiParameter("date_to", str, description="Inclusive end date (YYYY-MM-DD)."),
]


@extend_schema(tags=["Auth"])
class LoginView(APIView):
    """Log in with username or email and password."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [LoginRateThrottle]

    @extend_schema(request=LoginSerializer, responses={200: LoginResponseSerializer})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            services.record_login_activity(
                getattr(serializer, "user", None),
                request.data.get("username"),
                LoginActivity.Action.FAILED,
                request,
            )
            raise ValidationError(serializer.errors)
        user = serializer.validated_data["user"]
        token = services.login_user(user=user, request=request)
        return Response(LoginResponseSerializer({"token": token.key, "user": user}).data)


@extend_schema(tags=["Auth"])
class LogoutView(APIView):
    """Revoke the current token."""

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        services.logout_user(user=request.user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Auth"])
class MeView(APIView):
    """Read or update the signed-in user's own profile."""

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=UserSerializer, responses=UserSerializer)
    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = services.update_profile(user=request.user, data=serializer.validated_data)
        return Response(UserSerializer(user).data)


@extend_schema(tags=["Auth"])
class ChangePasswordView(APIView):
    """Users change their own password. The old token is replaced."""

    @extend_schema(request=PasswordChangeSerializer, responses=LoginResponseSerializer)
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        token = services.change_password(
            user=request.user, new_password=serializer.validated_data["new_password"]
        )
        return Response(LoginResponseSerializer({"token": token.key, "user": request.user}).data)


@extend_schema(tags=["Staff"])
@extend_schema_view(
    list=extend_schema(
        summary="List staff accounts",
        description="Accounts of the signed-in admin's gym only.",
        parameters=[STAFF_SEARCH_Parameter, ROLE_Parameter, ACTIVE_Parameter],
    ),
    create=extend_schema(summary="Create a staff account"),
    retrieve=extend_schema(summary="Get one staff account"),
    partial_update=extend_schema(summary="Edit a staff account"),
    deactivate=extend_schema(summary="Deactivate a staff account"),
    activate=extend_schema(summary="Activate a staff account"),
    reset_password=extend_schema(summary="Set a new password for a staff account"),
)
class StaffViewSet(viewsets.ModelViewSet):
    """Admins create, edit, deactivate and reset staff accounts.

    There is no public signup and no delete: accounts are deactivated so their
    history stays intact.
    """

    permission_classes = [IsAuthenticated, IsAdminRole]
    filter_backends = [filters.SearchFilter]
    search_fields = ["username", "email", "first_name", "last_name"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        user = getattr(self.request, "user", None)
        params = self.request.query_params
        return selectors.list_staff(
            tenant_id=getattr(user, "tenant_id", None),
            role=params.get("role"),
            is_active=params.get("is_active"),
        )

    def get_serializer_class(self):
        if self.action == "create":
            return StaffCreateSerializer
        if self.action in ("update", "partial_update"):
            return StaffUpdateSerializer
        return StaffSerializer

    @extend_schema(request=StaffCreateSerializer, responses={201: StaffSerializer})
    def create(self, request, *args, **kwargs):
        serializer = StaffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.create_staff(data=serializer.validated_data, actor=request.user)
        return Response(StaffSerializer(user).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=StaffUpdateSerializer, responses=StaffSerializer)
    def partial_update(self, request, *args, **kwargs):
        user = self.get_object()
        serializer = StaffUpdateSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = services.update_staff(user=user, data=serializer.validated_data, actor=request.user)
        return Response(StaffSerializer(user).data)

    @extend_schema(request=None, responses=StaffSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        user = services.deactivate_staff(user=self.get_object(), actor=request.user)
        return Response(StaffSerializer(user).data)

    @extend_schema(request=None, responses=StaffSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        user = services.activate_staff(user=self.get_object(), actor=request.user)
        return Response(StaffSerializer(user).data)

    @extend_schema(request=PasswordResetSerializer, responses={200: None})
    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.reset_staff_password(
            user=self.get_object(),
            new_password=serializer.validated_data["new_password"],
            actor=request.user,
        )
        return Response({"detail": "Password has been reset."})


@extend_schema(tags=["Audit"])
class LoginHistoryView(APIView):
    """Admins search login activity by user, action and date."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="List login activity",
        description="Paginated login, logout and failed-login events of this gym.",
        parameters=LOGIN_HISTORY_Parameters,
        responses=LoginActivitySerializer(many=True),
    )
    def get(self, request):
        params = request.query_params
        date_from, date_to = date_range_params(params)
        events = selectors.list_login_activity(
            tenant=request.user.tenant,
            username=params.get("username"),
            action=params.get("action"),
            date_from=date_from,
            date_to=date_to,
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(events, request, view=self)
        serializer = LoginActivitySerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)
