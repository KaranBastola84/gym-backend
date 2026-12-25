from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ClassBookingViewSet, GymClassViewSet

router = DefaultRouter()
router.register("classes", GymClassViewSet, basename="class")
router.register("class-bookings", ClassBookingViewSet, basename="class-booking")

urlpatterns = [
    path("", include(router.urls)),
]
