"""
URL configuration for gymcms project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core.views import BSDateView, HealthView

urlpatterns = [
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/utils/bs-date/", BSDateView.as_view(), name="bs-date"),
    path("admin/", admin.site.urls),
    path("api/accounts/", include("accounts.urls")),
    path("api/", include("members.urls")),
    path("api/", include("plans.urls")),
    path("api/platform/", include("platform_api.urls")),
    path("api/", include("audit.urls")),
    path("api/", include("gym_settings.urls")),
    path("api/", include("payments.urls")),
    path("api/", include("memberships.urls")),
    path("api/", include("attendance.urls")),
    path("api/", include("expenses.urls")),
    path("api/", include("reports.urls")),
    path("api/", include("trainers.urls")),
    path("api/", include("equipment.urls")),
    path("api/", include("enquiries.urls")),
    path("api/", include("landing.urls")),
    path("api/", include("classes.urls")),
    path("api/", include("shop.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
]

if getattr(settings, "ENABLE_DEBUG_TOOLBAR", False):
    import debug_toolbar

    urlpatterns = [path("__debug__/", include(debug_toolbar.urls)), *urlpatterns]
