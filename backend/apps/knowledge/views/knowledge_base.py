from django.db.models import Count, Q
from rest_framework.viewsets import ModelViewSet
from backend.api import ApiResponseMixin, ok
from apps.system_setting.permissions import IsSuperuser
from ..models import KnowledgeBase
from ..pagination import KnowledgePagination
from ..serializers import KnowledgeBaseSerializer
from ..services.knowledge_bases import (
    create_knowledge_base,
    delete_knowledge_base,
    update_knowledge_base,
)
from .base import _validate_path_ids


class KnowledgeBaseViewSet(ApiResponseMixin, ModelViewSet):
    serializer_class = KnowledgeBaseSerializer
    permission_classes = [IsSuperuser]
    pagination_class = KnowledgePagination
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _validate_path_ids(kwargs)

    def get_queryset(self):
        queryset = KnowledgeBase.objects.annotate(document_count=Count("documents"))
        if self.action == "list":
            keyword = self.request.query_params.get("keyword", "").strip()
            if keyword:
                queryset = queryset.filter(
                    Q(name__icontains=keyword) | Q(description__icontains=keyword)
                )
        return queryset

    def perform_create(self, serializer):
        create_knowledge_base(serializer, self.request.user)

    def perform_update(self, serializer):
        update_knowledge_base(serializer)

    def destroy(self, request, *args, **kwargs):
        delete_knowledge_base(self.get_object())
        return ok(message="知识库已删除。")
