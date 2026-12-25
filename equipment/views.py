from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole

from . import selectors, services
from .models import EquipmentFault
from .serializers import (
    EquipmentFaultSerializer,
    EquipmentSerializer,
    EquipmentWriteSerializer,
    FaultReportSerializer,
    FaultUpdateSerializer,
)


@extend_schema(tags=["Equipment"])
@extend_schema_view(
    list=extend_schema(
        summary="List equipment",
        parameters=[
            OpenApiParameter("search", str, description="Match name, category or serial."),
            OpenApiParameter("active", str, description="Set to 1 for active equipment only."),
            OpenApiParameter("condition", str, description="Filter by condition."),
        ],
    ),
    retrieve=extend_schema(summary="Get one equipment item"),
    create=extend_schema(summary="Add equipment (admins only)"),
    partial_update=extend_schema(summary="Edit equipment (admins only)"),
    deactivate=extend_schema(summary="Deactivate equipment (admins only)"),
    faults=extend_schema(summary="List or report faults for this equipment"),
)
class EquipmentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "deactivate"):
            return [IsAuthenticated(), IsAdminRole()]
        return [IsAuthenticated()]

    def get_queryset(self):
        params = self.request.query_params
        tenant = getattr(self.request.user, "tenant", None)
        if self.action == "retrieve":
            return selectors.list_equipment(tenant=tenant)
        return selectors.list_equipment(
            tenant=tenant,
            search=params.get("search"),
            active_only=params.get("active") == "1",
            condition=params.get("condition"),
        )

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
            return EquipmentWriteSerializer
        return EquipmentSerializer

    @extend_schema(request=EquipmentWriteSerializer, responses={201: EquipmentSerializer})
    def create(self, request):
        serializer = EquipmentWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        equipment = services.create_equipment(
            data=serializer.validated_data, user=request.user
        )
        return Response(self._detail(equipment), status=status.HTTP_201_CREATED)

    @extend_schema(request=EquipmentWriteSerializer, responses=EquipmentSerializer)
    def partial_update(self, request, pk=None):
        serializer = EquipmentWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        equipment = services.update_equipment(
            equipment=self.get_object(), data=serializer.validated_data, user=request.user
        )
        return Response(self._detail(equipment))

    @extend_schema(request=None, responses=EquipmentSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        equipment = services.deactivate_equipment(
            equipment=self.get_object(), user=request.user
        )
        return Response(self._detail(equipment))

    @extend_schema(
        summary="List faults or report a new fault",
        description="GET lists faults. POST reports a fault (FR-34).",
        request=FaultReportSerializer,
        responses={200: EquipmentFaultSerializer(many=True), 201: EquipmentFaultSerializer},
    )
    @action(detail=True, methods=["get", "post"])
    def faults(self, request, pk=None):
        equipment = self.get_object()
        if request.method == "GET":
            rows = selectors.list_faults(tenant=equipment.tenant, equipment_id=equipment.id)
            return Response(EquipmentFaultSerializer(rows, many=True).data)
        serializer = FaultReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fault = services.report_fault(
            equipment=equipment,
            description=serializer.validated_data["description"],
            user=request.user,
        )
        return Response(EquipmentFaultSerializer(fault).data, status=status.HTTP_201_CREATED)

    def _detail(self, equipment):
        tenant = getattr(self.request.user, "tenant", None)
        fresh = selectors.list_equipment(tenant=tenant).get(pk=equipment.pk)
        fresh = fresh.__class__.objects.prefetch_related("faults").get(pk=fresh.pk)
        return EquipmentSerializer(fresh).data


@extend_schema(tags=["Equipment"])
@extend_schema_view(
    list=extend_schema(
        summary="List equipment faults",
        parameters=[
            OpenApiParameter("equipment", int, description="Only faults of this equipment id."),
            OpenApiParameter("status", str, enum=list(EquipmentFault.Status.values)),
        ],
    ),
    retrieve=extend_schema(summary="Get one equipment fault"),
    update=extend_schema(summary="Update a fault and mark it resolved (admins only)"),
)
class EquipmentFaultViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    serializer_class = EquipmentFaultSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "update_status":
            return [IsAuthenticated(), IsAdminRole()]
        return [IsAuthenticated()]

    def get_queryset(self):
        from core.query_params import parse_int_param

        params = self.request.query_params
        tenant = getattr(self.request.user, "tenant", None)
        return selectors.list_faults(
            tenant=tenant,
            equipment_id=parse_int_param(params.get("equipment"), "equipment"),
            status=params.get("status"),
        )

    @extend_schema(request=FaultUpdateSerializer, responses=EquipmentFaultSerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def update_status(self, request, pk=None):
        serializer = FaultUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fault = services.update_fault(
            fault=self.get_object(),
            status=serializer.validated_data["status"],
            resolution_notes={
                "resolution_notes": serializer.validated_data.get("resolution_notes", "")
            },
            user=request.user,
        )
        return Response(EquipmentFaultSerializer(fault).data)
