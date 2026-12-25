from django.urls import path

from .views import (
    ActionListView,
    DailyClosingView,
    DashboardView,
    InactiveMembersView,
    ReportExportView,
    ReportSummaryView,
    StaffActivityView,
    UnusualActivityView,
)

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("reports/summary/", ReportSummaryView.as_view(), name="report-summary"),
    path("reports/summary/export/", ReportExportView.as_view(), name="report-export"),
    path("reports/staff-activity/", StaffActivityView.as_view(), name="staff-activity"),
    path("reports/daily-closing/", DailyClosingView.as_view(), name="daily-closing"),
    path("reports/action-list/", ActionListView.as_view(), name="action-list"),
    path("reports/inactive-members/", InactiveMembersView.as_view(), name="inactive-members"),
    path("reports/unusual-activity/", UnusualActivityView.as_view(), name="unusual-activity"),
]
