from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import CodeReviewRunViewSet, ConfigEntryViewSet

router = DefaultRouter()
router.register('runs', CodeReviewRunViewSet, basename='code-review-run')
router.register('configs', ConfigEntryViewSet, basename='config-entry')

urlpatterns = [
    path('', include(router.urls)),
]
