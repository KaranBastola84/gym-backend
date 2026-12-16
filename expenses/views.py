from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole

from . import selectors, services
from .serializers import (
    ExpenseCategorySerializer,
    ExpenseCreateSerializer,
    ExpenseSerializer,
)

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


@extend_schema(tags=['Expenses'])
@extend_schema_view(
    list=extend_schema(summary='List expense categories'),
    retrieve=extend_schema(summary='Get one expense category'),
    create=extend_schema(summary='Add an expense category (admins only)'),
    partial_update=extend_schema(summary='Edit an expense category (admins only)'),
    deactivate=extend_schema(summary='Deactivate an expense category (admins only)'),
)
class ExpenseCategoryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated, IsAdminRole]
    serializer_class = ExpenseCategorySerializer
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        return selectors.list_expense_categories(
            tenant=getattr(self.request.user, 'tenant', None)
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = services.create_expense_category(
            data=serializer.validated_data, user=request.user
        )
        return Response(
            self.get_serializer(category).data, status=status.HTTP_201_CREATED
        )

    def partial_update(self, request, *args, **kwargs):
        category = self.get_object()
        serializer = self.get_serializer(
            category, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        category = services.update_expense_category(
            category=category, data=serializer.validated_data, user=request.user
        )
        return Response(self.get_serializer(category).data)

    @extend_schema(request=None, responses=ExpenseCategorySerializer)
    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        category = services.deactivate_expense_category(
            category=self.get_object(), user=request.user
        )
        return Response(self.get_serializer(category).data)
