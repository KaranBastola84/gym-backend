from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import PlatformGymViewSet, PlatformUserViewSet

router = DefaultRouter()
router.register('gyms', PlatformGymViewSet, basename='platform-gym')
router.register('users', PlatformUserViewSet, basename='platform-user')

urlpatterns = [
    path('', include(router.urls)),
]
