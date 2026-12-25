from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import EquipmentFaultViewSet, EquipmentViewSet

router = DefaultRouter()
router.register("equipment", EquipmentViewSet, basename="equipment")
router.register("equipment-faults", EquipmentFaultViewSet, basename="equipment-fault")

urlpatterns = [
    path("", include(router.urls)),
]
