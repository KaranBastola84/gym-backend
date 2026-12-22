from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAdminRole
from core.tenancy import require_tenant

from . import services
from .serializers import GymSettingsSerializer


@extend_schema(tags=["Settings"])
class GymSettingsView(APIView):
    """Read and update the gym's settings. Admins only (FR-42)."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(
        summary="Get gym settings",
        responses=GymSettingsSerializer,
    )
    def get(self, request):
        settings = services.get_settings(tenant=require_tenant(request.user))
        return Response(GymSettingsSerializer(settings).data)

    @extend_schema(
        summary="Update gym settings",
        request=GymSettingsSerializer,
        responses=GymSettingsSerializer,
    )
    def patch(self, request):
        tenant = require_tenant(request.user)
        settings = services.get_settings(tenant=tenant)
        serializer = GymSettingsSerializer(settings, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        settings = services.update_settings(
            tenant=tenant,
            data=serializer.validated_data,
            user=request.user,
        )
        return Response(GymSettingsSerializer(settings).data)
