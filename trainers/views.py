from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole

from . import selectors, services
from .serializers import TrainerSerializer, TrainerWriteSerializer


@extend_schema(tags=["Trainers"])
@extend_schema_view(
    list=extend_schema(
        summary="List trainers",
        parameters=[
            OpenApiParameter("search", str, description="Match name or specialty."),
            OpenApiParameter("active", str, description="Set to 1 for active trainers only."),
        ],
    ),
    retrieve=extend_schema(summary="Get one trainer"),
    create=extend_schema(summary="Add a trainer (admins only)"),
    partial_update=extend_schema(summary="Edit a trainer (admins only)"),
    deactivate=extend_schema(summary="Deactivate a trainer (admins only)"),
)
class TrainerViewSet(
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
            return selectors.list_trainers(tenant=tenant)
        return selectors.list_trainers(
            tenant=tenant,
            search=params.get("search"),
            active_only=params.get("active") == "1",
        )

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
            return TrainerWriteSerializer
        return TrainerSerializer

    @extend_schema(request=TrainerWriteSerializer, responses={201: TrainerSerializer})
    def create(self, request):
        serializer = TrainerWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trainer = services.create_trainer(data=serializer.validated_data, user=request.user)
        return Response(self._detail(trainer), status=status.HTTP_201_CREATED)

    @extend_schema(request=TrainerWriteSerializer, responses=TrainerSerializer)
    def partial_update(self, request, pk=None):
        serializer = TrainerWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        trainer = services.update_trainer(
            trainer=self.get_object(), data=serializer.validated_data, user=request.user
        )
        return Response(self._detail(trainer))

    @extend_schema(request=None, responses=TrainerSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        trainer = services.deactivate_trainer(trainer=self.get_object(), user=request.user)
        return Response(self._detail(trainer))

    def _detail(self, trainer):
        tenant = getattr(self.request.user, "tenant", None)
        fresh = selectors.list_trainers(tenant=tenant).get(pk=trainer.pk)
        return TrainerSerializer(fresh).data
