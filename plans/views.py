from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole

from . import selectors, services
from .serializers import PlanDetailSerializer, PlanListSerializer, PlanWriteSerializer

SEARCH_Parameter = OpenApiParameter(
    'search',
    str,
    description='Match the plan name.',
)
STATUS_Parameter = OpenApiParameter(
    'status',
    str,
    enum=list(selectors.ACTIVE_CHOICES),
    default='active',
    description='Which plans to list. Detail and deactivate work on any plan.',
)


@extend_schema(tags=['Plans'])
@extend_schema_view(
    list=extend_schema(
        summary='List plans',
        description=(
            "Plans of the signed-in user's gym. "
            'Inactive plans are hidden by default.'
        ),
        parameters=[SEARCH_Parameter, STATUS_Parameter],
    ),
    retrieve=extend_schema(
        summary='Get one plan',
        description='Returns the plan even when it is inactive.',
    ),
    create=extend_schema(summary='Create a plan'),
    partial_update=extend_schema(summary='Edit a plan'),
    deactivate=extend_schema(summary='Deactivate a plan'),
)
class PlanViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Plans of the signed-in user's gym. Everyone can read; only admins write."""

    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_permissions(self):
        if self.action in ('create', 'partial_update', 'deactivate'):
            return [IsAuthenticated(), IsAdminRole()]
        return [IsAuthenticated()]

    def get_queryset(self):
        status_filter = self.request.query_params.get('status', 'active')
        if self.action == 'retrieve':
            status_filter = 'all'
        if status_filter not in selectors.ACTIVE_CHOICES:
            status_filter = 'active'
        return selectors.list_plans(
            tenant=getattr(self.request.user, 'tenant', None),
            search=self.request.query_params.get('search'),
            status=status_filter,
        )

    def get_serializer_class(self):
        if self.action == 'list':
            return PlanListSerializer
        if self.action == 'retrieve':
            return PlanDetailSerializer
        return PlanWriteSerializer

    @extend_schema(request=PlanWriteSerializer, responses={201: PlanDetailSerializer})
    def create(self, request, *args, **kwargs):
        serializer = PlanWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = services.create_plan(data=serializer.validated_data, user=request.user)
        return Response(PlanDetailSerializer(plan).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=PlanWriteSerializer, responses=PlanDetailSerializer)
    def partial_update(self, request, *args, **kwargs):
        plan = self.get_object()
        serializer = PlanWriteSerializer(plan, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        plan = services.update_plan(
            plan=plan, data=serializer.validated_data, user=request.user
        )
        return Response(PlanDetailSerializer(plan).data)

    @extend_schema(request=None, responses=PlanDetailSerializer)
    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        plan = services.deactivate_plan(plan=self.get_object(), user=request.user)
        return Response(PlanDetailSerializer(plan).data)
