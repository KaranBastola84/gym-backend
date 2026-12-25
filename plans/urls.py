from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import OfferViewSet, PlanViewSet

router = DefaultRouter()
router.register("plans", PlanViewSet, basename="plan")
router.register("offers", OfferViewSet, basename="offer")

urlpatterns = [
    path("", include(router.urls)),
]
