from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (
    CodeReviewOverviewView,
    KnowledgeOverviewView,
    LLMModelViewSet,
    LLMProviderViewSet,
    MCPOverviewView,
    MemoryOverviewView,
    SelectionDetailView,
    SelectionListView,
    SkillOverviewView,
)

router = DefaultRouter()
router.register("llm/providers", LLMProviderViewSet, basename="llm-provider")
router.register("llm/models", LLMModelViewSet, basename="llm-model")

urlpatterns = [
    path("overview/skills/", SkillOverviewView.as_view(), name="overview-skills"),
    path("overview/mcp/", MCPOverviewView.as_view(), name="overview-mcp"),
    path(
        "overview/code-review/",
        CodeReviewOverviewView.as_view(),
        name="overview-code-review",
    ),
    path(
        "overview/knowledge/",
        KnowledgeOverviewView.as_view(),
        name="overview-knowledge",
    ),
    path(
        "overview/memory/",
        MemoryOverviewView.as_view(),
        name="overview-memory",
    ),
    path("llm/selections/", SelectionListView.as_view()),
    path("llm/selections/<str:category>/", SelectionDetailView.as_view()),
] + router.urls
