from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    LandingPageView,
    LandingPhotoViewSet,
    LandingReviewViewSet,
    LandingSectionViewSet,
    PublicLandingEnquiryView,
    PublicLandingPhotoView,
    PublicLandingView,
)

admin_router = DefaultRouter()
admin_router.register("sections", LandingSectionViewSet, basename="landing-section")
admin_router.register("photos", LandingPhotoViewSet, basename="landing-photo")
admin_router.register("reviews", LandingReviewViewSet, basename="landing-review")

urlpatterns = [
    path("landing/", LandingPageView.as_view(), name="landing-page"),
    path("landing/", include(admin_router.urls)),
    path(
        "public/landing/<slug:slug>/",
        PublicLandingView.as_view(),
        name="public-landing",
    ),
    path(
        "public/landing/<slug:slug>/enquiries/",
        PublicLandingEnquiryView.as_view(),
        name="public-landing-enquiry",
    ),
    path(
        "public/landing/<slug:slug>/photos/<int:photo_id>/",
        PublicLandingPhotoView.as_view(),
        name="public-landing-photo",
    ),
]
