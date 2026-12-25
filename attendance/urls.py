from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AttendanceViewSet, GroupViewSet, StaffAttendanceViewSet

router = DefaultRouter()
router.register("attendance", AttendanceViewSet, basename="attendance")
router.register("staff-attendance", StaffAttendanceViewSet, basename="staff-attendance")
router.register("groups", GroupViewSet, basename="group")

urlpatterns = [
    path("", include(router.urls)),
]
