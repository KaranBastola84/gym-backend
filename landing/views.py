import mimetypes

from django.http import FileResponse, Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.exceptions import DomainError
from core.models import Tenant
from core.permissions import IsAdminRole
from core.tenancy import require_tenant

from . import selectors, services
from .models import LandingPage, LandingPhoto
from .serializers import (
    LandingPageSerializer,
    LandingPhotoSerializer,
    LandingPhotoWriteSerializer,
    LandingReviewSerializer,
    LandingSectionSerializer,
    PublicEnquirySerializer,
    PublicLandingSerializer,
)


@extend_schema(tags=["Landing page"])
class LandingPageView(APIView):
    """Read and update the gym's landing page settings. Admins only (FR-79)."""

    permission_classes = [IsAuthenticated, IsAdminRole]

    @extend_schema(summary="Get landing page settings", responses=LandingPageSerializer)
    def get(self, request):
        tenant = require_tenant(request.user)
        page = services.get_or_create_page(tenant=tenant)
        return Response(LandingPageSerializer(page).data)

    @extend_schema(
        summary="Update landing page settings",
        request=LandingPageSerializer,
        responses=LandingPageSerializer,
    )
    def patch(self, request):
        tenant = require_tenant(request.user)
        serializer = LandingPageSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        page = services.update_page(
            tenant=tenant, data=serializer.validated_data, user=request.user
        )
        return Response(LandingPageSerializer(page).data)


@extend_schema(tags=["Landing page"])
class LandingSectionViewSet(viewsets.GenericViewSet):
    """Add, edit, hide and reorder landing page sections (FR-79). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]
    serializer_class = LandingSectionSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        tenant = getattr(self.request.user, "tenant", None)
        return selectors.list_sections(tenant=tenant)

    @extend_schema(summary="List landing sections", responses=LandingSectionSerializer(many=True))
    def list(self, request):
        return Response(LandingSectionSerializer(self.get_queryset(), many=True).data)

    @extend_schema(
        summary="Add a landing section",
        request=LandingSectionSerializer,
        responses={201: LandingSectionSerializer},
    )
    def create(self, request):
        serializer = LandingSectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        section = services.create_section(
            tenant=require_tenant(request.user), data=serializer.validated_data
        )
        return Response(LandingSectionSerializer(section).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary="Get one landing section", responses=LandingSectionSerializer)
    def retrieve(self, request, pk=None):
        return Response(LandingSectionSerializer(self.get_object()).data)

    @extend_schema(
        summary="Edit a landing section",
        request=LandingSectionSerializer,
        responses=LandingSectionSerializer,
    )
    def partial_update(self, request, pk=None):
        section = self.get_object()
        serializer = LandingSectionSerializer(section, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        section = services.update_section(section=section, data=serializer.validated_data)
        return Response(LandingSectionSerializer(section).data)

    @extend_schema(summary="Delete a landing section", request=None)
    def destroy(self, request, pk=None):
        services.delete_section(section=self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Landing page"])
class LandingPhotoViewSet(viewsets.GenericViewSet):
    """Upload, edit, hide and reorder landing page photos (FR-79). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]
    serializer_class = LandingPhotoSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        tenant = getattr(self.request.user, "tenant", None)
        return selectors.list_photos(tenant=tenant)

    @extend_schema(summary="List landing photos", responses=LandingPhotoSerializer(many=True))
    def list(self, request):
        return Response(LandingPhotoSerializer(self.get_queryset(), many=True).data)

    @extend_schema(
        summary="Upload a landing photo",
        request=LandingPhotoWriteSerializer,
        responses={201: LandingPhotoSerializer},
    )
    def create(self, request):
        serializer = LandingPhotoWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not data.get("image"):
            raise DomainError("Choose a photo to upload.", code="photo_required")
        photo = services.create_photo(tenant=require_tenant(request.user), data=data)
        return Response(LandingPhotoSerializer(photo).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary="Get one landing photo", responses=LandingPhotoSerializer)
    def retrieve(self, request, pk=None):
        return Response(LandingPhotoSerializer(self.get_object()).data)

    @extend_schema(
        summary="Edit a landing photo",
        request=LandingPhotoWriteSerializer,
        responses=LandingPhotoSerializer,
    )
    def partial_update(self, request, pk=None):
        serializer = LandingPhotoWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        photo = services.update_photo(photo=self.get_object(), data=serializer.validated_data)
        return Response(LandingPhotoSerializer(photo).data)

    @extend_schema(summary="Delete a landing photo", request=None)
    def destroy(self, request, pk=None):
        services.delete_photo(photo=self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Landing page"])
class LandingReviewViewSet(viewsets.GenericViewSet):
    """Manage genuine reviews. Publishing needs consent (FR-80, FR-84). Admins only."""

    permission_classes = [IsAuthenticated, IsAdminRole]
    serializer_class = LandingReviewSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        tenant = getattr(self.request.user, "tenant", None)
        return selectors.list_reviews(tenant=tenant)

    @extend_schema(summary="List reviews", responses=LandingReviewSerializer(many=True))
    def list(self, request):
        return Response(LandingReviewSerializer(self.get_queryset(), many=True).data)

    @extend_schema(
        summary="Add a review",
        request=LandingReviewSerializer,
        responses={201: LandingReviewSerializer},
    )
    def create(self, request):
        serializer = LandingReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = services.create_review(
            tenant=require_tenant(request.user), data=serializer.validated_data
        )
        return Response(LandingReviewSerializer(review).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary="Get one review", responses=LandingReviewSerializer)
    def retrieve(self, request, pk=None):
        return Response(LandingReviewSerializer(self.get_object()).data)

    @extend_schema(
        summary="Edit or publish a review",
        request=LandingReviewSerializer,
        responses=LandingReviewSerializer,
    )
    def partial_update(self, request, pk=None):
        review = self.get_object()
        serializer = LandingReviewSerializer(review, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        review = services.update_review(review=review, data=serializer.validated_data)
        return Response(LandingReviewSerializer(review).data)

    @extend_schema(summary="Delete a review", request=None)
    def destroy(self, request, pk=None):
        services.delete_review(review=self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Public"])
class PublicLandingView(APIView):
    """Public landing page for one gym, found by slug (FR-78, FR-82). No login needed."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        summary="Get a public landing page by gym slug",
        responses=PublicLandingSerializer,
    )
    def get(self, request, slug):
        tenant = Tenant.objects.filter(slug=slug, is_active=True).first()
        page = (
            LandingPage.objects.select_related("tenant")
            .filter(tenant=tenant, is_published=True)
            .first()
            if tenant
            else None
        )
        if page is None:
            raise DomainError("Page not found.", code="not_found", status_code=404)
        content = selectors.build_public_content(tenant=tenant, page=page)
        return Response(PublicLandingSerializer(content).data)


@extend_schema(tags=["Public"])
class PublicLandingEnquiryView(APIView):
    """Public enquiry form with a honeypot and strict rate limit (FR-83)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "enquiry"

    @extend_schema(
        summary="Send an enquiry from the landing page",
        request=PublicEnquirySerializer,
        responses={201: {"type": "object"}},
    )
    def post(self, request, slug):
        tenant = Tenant.objects.filter(slug=slug, is_active=True).first()
        if tenant is None:
            raise DomainError("Page not found.", code="not_found", status_code=404)
        serializer = PublicEnquirySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services.submit_public_enquiry(
            tenant=tenant,
            data=data,
            honeypot=data.get("website", ""),
        )
        return Response(
            {"message": "Thank you. The gym will contact you soon."},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Public"])
class PublicLandingPhotoView(APIView):
    """Serve a landing photo only while the page and photo are visible (FR-82)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        summary="Download a public landing photo",
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request, slug, photo_id):
        tenant = Tenant.objects.filter(slug=slug, is_active=True).first()
        page_published = (
            LandingPage.objects.filter(tenant=tenant, is_published=True).exists()
            if tenant
            else False
        )
        photo = (
            LandingPhoto.all_objects.filter(
                tenant=tenant, pk=photo_id, is_visible=True
            ).first()
            if page_published
            else None
        )
        if photo is None or not photo.image:
            raise Http404
        content_type, _ = mimetypes.guess_type(photo.image.name)
        response = FileResponse(
            photo.image.open("rb"),
            content_type=content_type or "application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = "inline"
        return response
