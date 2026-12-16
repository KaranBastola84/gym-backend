from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ExpenseCategoryViewSet, ExpenseViewSet

router = DefaultRouter()
router.register('expenses', ExpenseViewSet, basename='expense')
router.register(
    'expense-categories', ExpenseCategoryViewSet, basename='expense-category'
)

urlpatterns = [
    path('', include(router.urls)),
]
