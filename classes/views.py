from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import IsAdminRole
from core.query_params import date_range_params, parse_int_param

from . import selectors, services
from .serializers import (
    ClassBookingCreateSerializer,
    ClassBookingSerializer,
    GymClassSerializer,
    GymClassWriteSerializer,
)


@extend_schema(tags=["Classes"])
@extend_schema_view(
    list=extend_schema(
        summary="List classes",
        parameters=[
            OpenApiParameter("date_from", str, description="Inclusive start date."),
            OpenApiParameter("date_to", str, description="Inclusive end date."),
            OpenApiParameter("active", str, description="Set to 1 for active classes."),
            OpenApiParameter("trainer", int, description="Filter by trainer id."),
        ],
    ),
    retrieve=extend_schema(summary="Get one class"),
    create=extend_schema(summary="Schedule a class (admins only)"),
    partial_update=extend_schema(summary="Edit a class (admins only)"),
    deactivate=extend_schema(summary="Deactivate a class (admins only)"),
    bookings=extend_schema(summary="List bookings of a class"),
    book=extend_schema(
        summary="Book a member on a class",
        request=ClassBookingCreateSerializer,
        responses={201: ClassBookingSerializer},
    ),
)
class GymClassViewSet(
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
            return selectors.list_classes(tenant=tenant)
        date_from, date_to = date_range_params(params)
        return selectors.list_classes(
            tenant=tenant,
            date_from=date_from,
            date_to=date_to,
            active_only=params.get("active") == "1",
            trainer_id=parse_int_param(params.get("trainer"), "trainer"),
        )

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
            return GymClassWriteSerializer
        return GymClassSerializer

    @extend_schema(request=GymClassWriteSerializer, responses={201: GymClassSerializer})
    def create(self, request):
        serializer = GymClassWriteSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        gym_class = services.create_class(
            data=serializer.validated_data, user=request.user
        )
        return Response(self._detail(gym_class), status=status.HTTP_201_CREATED)

    @extend_schema(request=GymClassWriteSerializer, responses=GymClassSerializer)
    def partial_update(self, request, pk=None):
        serializer = GymClassWriteSerializer(
            data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        gym_class = services.update_class(
            gym_class=self.get_object(), data=serializer.validated_data, user=request.user
        )
        return Response(self._detail(gym_class))

    @extend_schema(request=None, responses=GymClassSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        gym_class = services.deactivate_class(gym_class=self.get_object(), user=request.user)
        return Response(self._detail(gym_class))

    @extend_schema(responses=ClassBookingSerializer(many=True))
    @action(detail=True, methods=["get"])
    def bookings(self, request, pk=None):
        gym_class = self.get_object()
        rows = selectors.list_bookings(tenant=gym_class.tenant, class_id=gym_class.id)
        return Response(ClassBookingSerializer(rows, many=True).data)

    @extend_schema(
        request=ClassBookingCreateSerializer, responses={201: ClassBookingSerializer}
    )
    @action(detail=True, methods=["post"])
    def book(self, request, pk=None):
        gym_class = self.get_object()
        serializer = ClassBookingCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        booking = services.book_class(
            gym_class=gym_class,
            member=serializer.validated_data["member"],
            user=request.user,
        )
        return Response(ClassBookingSerializer(booking).data, status=status.HTTP_201_CREATED)

    def _detail(self, gym_class):
        tenant = getattr(self.request.user, "tenant", None)
        fresh = selectors.list_classes(tenant=tenant).get(pk=gym_class.pk)
        return GymClassSerializer(fresh).data


@extend_schema(tags=["Classes"])
class ClassBookingViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    serializer_class = ClassBookingSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        params = self.request.query_params
        tenant = getattr(self.request.user, "tenant", None)
        return selectors.list_bookings(
            tenant=tenant,
            class_id=parse_int_param(params.get("class"), "class"),
            member_id=parse_int_param(params.get("member"), "member"),
            status=params.get("status"),
        )

    @extend_schema(summary="Cancel a booking", request=None, responses=ClassBookingSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        booking = services.cancel_booking(booking=self.get_object(), user=request.user)
        return Response(ClassBookingSerializer(booking).data)
