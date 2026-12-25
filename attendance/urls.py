from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AttendanceViewSet,
    DeviceScanView,
    GroupViewSet,
    MemberCredentialViewSet,
    StaffAttendanceViewSet,
)

router = DefaultRouter()
router.register("attendance", AttendanceViewSet, basename="attendance")
router.register("staff-attendance", StaffAttendanceViewSet, basename="staff-attendance")
router.register("groups", GroupViewSet, basename="group")
router.register("member-credentials", MemberCredentialViewSet, basename="member-credential")

urlpatterns = [
    path("attendance/device-scan/", DeviceScanView.as_view(), name="device-scan"),
    path("", include(router.urls)),
]
