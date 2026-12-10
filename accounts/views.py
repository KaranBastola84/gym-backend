from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import filters, serializers, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.exceptions import DomainError
from core.permissions import IsAdminRole
from core.tenancy import get_current_tenant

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


def client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip() or None
    return request.META.get('REMOTE_ADDR') or None


def record_login_activity(user, identifier, action, request):
    LoginActivity.objects.create(
        user=user,
        tenant=user.tenant if user else get_current_tenant(),
        identifier=(identifier or '')[:150],
        action=action,
        ip_address=client_ip(request),
        user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
    )


class LoginView(APIView):
    """Log in with username or email and password."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(request=LoginSerializer, responses={200: LoginResponseSerializer})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            record_login_activity(
                getattr(serializer, 'user', None),
                request.data.get('username'),
                LoginActivity.Action.FAILED,
                request,
            )
            raise ValidationError(serializer.errors)

        user = serializer.validated_data['user']
        token, _ = Token.objects.get_or_create(user=user)
        user.last_login = timezone.now()
        user.save(update_fields=['last_login'])
        record_login_activity(user, user.username, LoginActivity.Action.LOGIN, request)
        return Response(LoginResponseSerializer({'token': token.key, 'user': user}).data)


class LogoutView(APIView):
    """Revoke the current token."""

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        record_login_activity(
            request.user, request.user.username, LoginActivity.Action.LOGOUT, request
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """Read or update the signed-in user's own profile."""

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=UserSerializer, responses=UserSerializer)
    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ChangePasswordView(APIView):
    """Users change their own password. The old token is replaced."""

    @extend_schema(request=PasswordChangeSerializer, responses=LoginResponseSerializer)
    def post(self, request):
        serializer = PasswordChangeSerializer(
            data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)

        user = request.user
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])

        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)
        return Response(LoginResponseSerializer({'token': token.key, 'user': user}).data)


class StaffViewSet(viewsets.ModelViewSet):
    """Admins create, edit, deactivate and reset staff accounts.

    There is no public signup and no delete: accounts are deactivated so their
    history stays intact.
    """

    permission_classes = [IsAuthenticated, IsAdminRole]
    filter_backends = [filters.SearchFilter]
    search_fields = ['username', 'email', 'first_name', 'last_name']
    http_method_names = ['get', 'post', 'patch', 'put', 'head', 'options']

    def get_queryset(self):
        queryset = User.objects.filter(tenant=self.request.user.tenant).order_by('date_joined')
        role = self.request.query_params.get('role')
        if role in User.Role.values:
            queryset = queryset.filter(role=role)
        is_active = self.request.query_params.get('is_active')
        if is_active in ('true', 'false'):
            queryset = queryset.filter(is_active=is_active == 'true')
        return queryset

    def get_serializer_class(self):
        if self.action == 'create':
            return StaffCreateSerializer
        if self.action in ('update', 'partial_update'):
            return StaffUpdateSerializer
        return StaffSerializer

    def perform_update(self, serializer):
        if serializer.instance == self.request.user and serializer.validated_data.get(
            'is_active'
        ) is False:
            raise serializers.ValidationError(
                {'is_active': 'You cannot deactivate your own account.'}
            )
        serializer.save()

    @extend_schema(request=None, responses=StaffSerializer)
    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        user = self.get_object()
        if user == request.user:
            raise DomainError(
                'You cannot deactivate your own account.',
                code='self_deactivation_not_allowed',
            )
        user.is_active = False
        user.save(update_fields=['is_active'])
        Token.objects.filter(user=user).delete()
        return Response(StaffSerializer(user).data)

    @extend_schema(request=None, responses=StaffSerializer)
    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        user = self.get_object()
        user.is_active = True
        user.save(update_fields=['is_active'])
        return Response(StaffSerializer(user).data)

    @extend_schema(request=PasswordResetSerializer, responses={200: None})
    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        user = self.get_object()
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        Token.objects.filter(user=user).delete()
        return Response({'detail': 'Password has been reset.'})


class LoginHistoryView(APIView):
    """Admins search login activity by user, action and date."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(responses=LoginActivitySerializer(many=True))
    def get(self, request):
        queryset = LoginActivity.objects.filter(tenant=request.user.tenant).select_related('user')
        username = request.query_params.get('username')
        if username:
            queryset = queryset.filter(
                Q(user__username__iexact=username) | Q(identifier__iexact=username)
            )
        action = request.query_params.get('action')
        if action in LoginActivity.Action.values:
            queryset = queryset.filter(action=action)
        date_from = request.query_params.get('date_from')
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        date_to = request.query_params.get('date_to')
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return Response(LoginActivitySerializer(queryset[:500], many=True).data)
