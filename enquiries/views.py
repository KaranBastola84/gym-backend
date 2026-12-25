from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import selectors, services
from .models import Enquiry
from .serializers import (
    EnquiryFollowUpCreateSerializer,
    EnquirySerializer,
    EnquiryWriteSerializer,
)


@extend_schema(tags=["Enquiries"])
@extend_schema_view(
    list=extend_schema(
        summary="List enquiries",
        description="People who asked about joining but have not joined yet (FR-12).",
        parameters=[
            OpenApiParameter("status", str, enum=list(Enquiry.Status.values)),
            OpenApiParameter("search", str, description="Match name, phone or email."),
            OpenApiParameter(
                "due", str, description="Set to 1 for follow-ups due today or earlier."
            ),
        ],
    ),
    retrieve=extend_schema(summary="Get one enquiry with follow-ups"),
    create=extend_schema(summary="Record an enquiry"),
    partial_update=extend_schema(summary="Edit an enquiry"),
    add_follow_up=extend_schema(
        summary="Add a follow-up note",
        request=EnquiryFollowUpCreateSerializer,
        responses={201: EnquirySerializer},
    ),
)
class EnquiryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        params = self.request.query_params
        tenant = getattr(self.request.user, "tenant", None)
        if self.action == "retrieve":
            return selectors.list_enquiries(tenant=tenant)
        return selectors.list_enquiries(
            tenant=tenant,
            status=params.get("status"),
            search=params.get("search"),
            due_only=params.get("due") == "1",
        )

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
            return EnquiryWriteSerializer
        return EnquirySerializer

    @extend_schema(request=EnquiryWriteSerializer, responses={201: EnquirySerializer})
    def create(self, request):
        serializer = EnquiryWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enquiry = services.create_enquiry(data=serializer.validated_data, user=request.user)
        return Response(self._detail(enquiry), status=status.HTTP_201_CREATED)

    @extend_schema(request=EnquiryWriteSerializer, responses=EnquirySerializer)
    def partial_update(self, request, pk=None):
        serializer = EnquiryWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        enquiry = services.update_enquiry(
            enquiry=self.get_object(), data=serializer.validated_data
        )
        return Response(self._detail(enquiry))

    @extend_schema(
        request=EnquiryFollowUpCreateSerializer,
        responses={201: EnquirySerializer},
    )
    @action(detail=True, methods=["post"], url_path="follow-ups")
    def add_follow_up(self, request, pk=None):
        enquiry = self.get_object()
        serializer = EnquiryFollowUpCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        enquiry, _ = services.add_follow_up(
            enquiry=enquiry,
            note=data["note"],
            user=request.user,
            next_follow_up_date=data.get("next_follow_up_date"),
            status=data.get("status"),
        )
        return Response(self._detail(enquiry), status=status.HTTP_201_CREATED)

    def _detail(self, enquiry):
        tenant = getattr(self.request.user, "tenant", None)
        fresh = selectors.list_enquiries(tenant=tenant).get(pk=enquiry.pk)
        fresh = fresh.__class__.objects.prefetch_related("followups").get(pk=fresh.pk)
        return EnquirySerializer(fresh).data
