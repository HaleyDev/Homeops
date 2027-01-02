from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from backend.api import ApiResponseMixin, ok

from ..serializers import CodeReviewOverviewQuerySerializer
from ..services import (
    get_code_review_overview_stats,
    get_knowledge_overview_stats,
    get_mcp_overview_stats,
    get_memory_overview_stats,
    get_skill_overview_stats,
)


class SkillOverviewView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        return ok(get_skill_overview_stats())


class MCPOverviewView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        return ok(get_mcp_overview_stats())


class CodeReviewOverviewView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        serializer = CodeReviewOverviewQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return ok(
            get_code_review_overview_stats(serializer.validated_data['days'])
        )


class KnowledgeOverviewView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        return ok(get_knowledge_overview_stats())


class MemoryOverviewView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        return ok(get_memory_overview_stats())

