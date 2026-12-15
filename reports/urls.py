from django.urls import path

from .views import DashboardView, ReportSummaryView

urlpatterns = [
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    path('reports/summary/', ReportSummaryView.as_view(), name='report-summary'),
]
