from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole

from . import selectors, services
from .serializers import ExpenseCreateSerializer, ExpenseSerializer

FILTER_Parameters = [
    OpenApiParameter('date_from', str, description='Inclusive start date (YYYY-MM-DD).'),
    OpenApiParameter('date_to', str, description='Inclusive end date (YYYY-MM-DD).'),
    OpenApiParameter('category', str, description='Only this category.'),
    OpenApiParameter('search', str, description='Match category or description.'),
]


@extend_schema(tags=['Expenses'])
@extend_schema_view(
    list=extend_schema(
        summary='List expenses',
        description='Expenses of the signed-in user\'s gym. Admins only (FR-36).',
        parameters=FILTER_Parameters,
    ),
    retrieve=extend_schema(summary='Get one expense'),
    create=extend_schema(summary='Record an expense'),
)
class ExpenseViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        params = self.request.query_params
        tenant = getattr(self.request.user, 'tenant', None)
        if self.action == 'retrieve':
            return selectors.list_expenses(tenant=tenant)
        return selectors.list_expenses(
            tenant=tenant,
            date_from=params.get('date_from'),
            date_to=params.get('date_to'),
            category=params.get('category'),
            search=params.get('search'),
        )

    def get_serializer_class(self):
        if self.action == 'create':
            return ExpenseCreateSerializer
        return ExpenseSerializer

    @extend_schema(
        request=ExpenseCreateSerializer, responses={201: ExpenseSerializer}
    )
    def create(self, request, *args, **kwargs):
        serializer = ExpenseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expense = services.record_expense(
            data=serializer.validated_data, user=request.user
        )
        return Response(ExpenseSerializer(expense).data, status=status.HTTP_201_CREATED)
