from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.views import APIView
from backend.api import ApiResponseMixin, ok
from apps.system_setting.permissions import IsSuperuser
from ..models import KnowledgeBase, KnowledgeDocument
from ..serializers import KnowledgeDocumentSerializer
from ..services.knowledge_documents import (
    delete_document,
    retry_document,
    upload_document,
)
from .base import TaskDispatchFailed, _validate_path_ids


class KnowledgeDocumentListView(ApiResponseMixin, APIView):
    permission_classes = [IsSuperuser]
    parser_classes = [MultiPartParser, FormParser]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _validate_path_ids(kwargs)

    def get(self, request, knowledge_base_id):
        get_object_or_404(KnowledgeBase, pk=knowledge_base_id)
        documents = KnowledgeDocument.objects.filter(
            knowledge_base_id=knowledge_base_id
        )
        serializer = KnowledgeDocumentSerializer(documents, many=True)
        return ok({"items": serializer.data})

    def post(self, request, knowledge_base_id):
        document = upload_document(
            knowledge_base_id,
            request.FILES,
            request.user,
        )
        message = (
            "文件已上传，但向量化任务投递失败，请重试。"
            if document.status == KnowledgeDocument.Status.FAILED
            else "文件已上传，等待向量化。"
        )
        return ok(
            KnowledgeDocumentSerializer(document).data,
            message=message,
            status_code=status.HTTP_201_CREATED,
        )


class KnowledgeDocumentRetryView(ApiResponseMixin, APIView):
    permission_classes = [IsSuperuser]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _validate_path_ids(kwargs)

    def post(self, request, knowledge_base_id, document_id):
        document, dispatched = retry_document(knowledge_base_id, document_id)
        if not dispatched:
            raise TaskDispatchFailed()
        return ok(
            KnowledgeDocumentSerializer(document).data,
            message="已重新投递向量化任务。",
            status_code=status.HTTP_202_ACCEPTED,
        )


class KnowledgeDocumentDetailView(ApiResponseMixin, APIView):
    permission_classes = [IsSuperuser]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _validate_path_ids(kwargs)

    def delete(self, request, knowledge_base_id, document_id):
        delete_document(knowledge_base_id, document_id)
        return ok(message="文件已删除。")
