from rest_framework import serializers
from ..models import KnowledgeDocument


class KnowledgeDocumentSerializer(serializers.ModelSerializer):
    knowledge_base_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = KnowledgeDocument
        fields = (
            "id",
            "knowledge_base_id",
            "original_name",
            "mime_type",
            "extension",
            "size_bytes",
            "status",
            "error_message",
            "processed_at",
            "created_at",
        )
        read_only_fields = fields
