from django.urls import path

from .views import (
    DailyClosingView,
    DashboardView,
    ReportExportView,
    ReportSummaryView,
    StaffActivityView,
)

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("reports/summary/", ReportSummaryView.as_view(), name="report-summary"),
    path("reports/summary/export/", ReportExportView.as_view(), name="report-export"),
    path("reports/staff-activity/", StaffActivityView.as_view(), name="staff-activity"),
    path("reports/daily-closing/", DailyClosingView.as_view(), name="daily-closing"),
]
