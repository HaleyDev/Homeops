import logging

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.db.models import Count, F, Q
from pgvector.django import CosineDistance

from apps.knowledge.embeddings import EmbeddingError, OpenAICompatibleEmbedder
from apps.knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeDocumentChunk,
)
from apps.system_setting.models import ModelType
from apps.system_setting.services import (
    ModelConfigurationError,
    get_effective_model_config,
)

DEFAULT_TOP_K = 5
MAX_TOP_K = 10
MAX_QUERY_LENGTH = 1000
logger = logging.getLogger(__name__)


def _error(message):
    return {'status': 'error', 'error_message': message}


def _active_user_exists(user_id):
    return get_user_model().objects.filter(pk=user_id, is_active=True).exists()


def list_knowledge_bases(user_id: int) -> dict:
    try:
        if not _active_user_exists(user_id):
            return _error('当前用户不可用，请重新登录后再查询知识库。')
        items = list(
            KnowledgeBase.objects.annotate(
                ready_document_count=Count(
                    'documents',
                    filter=Q(documents__status=KnowledgeDocument.Status.READY),
                    distinct=True,
                )
            )
            .order_by('name', 'id')
            .values('id', 'name', 'description', 'ready_document_count')
        )
        return {'status': 'success', 'total': len(items), 'items': items}
    except DatabaseError:
        logger.exception('Knowledge base list query failed user_id=%s', user_id)
        return _error('知识库列表暂时无法读取，请稍后重试。')


def search_knowledge(
    user_id: int,
    knowledge_base_id: int,
    query: str,
    top_k: int = DEFAULT_TOP_K,
) -> dict:
    if isinstance(knowledge_base_id, bool) or not isinstance(knowledge_base_id, int):
        return _error('knowledge_base_id 必须是有效的知识库 ID。')
    if knowledge_base_id <= 0:
        return _error('knowledge_base_id 必须是有效的知识库 ID。')
    if not isinstance(query, str) or not query.strip():
        return _error('query 不能为空。')
    query = query.strip()
    if len(query) > MAX_QUERY_LENGTH:
        return _error(f'query 最长为 {MAX_QUERY_LENGTH} 个字符。')
    if isinstance(top_k, bool) or not isinstance(top_k, int):
        return _error(f'top_k 必须是 1～{MAX_TOP_K} 之间的整数。')
    if not 1 <= top_k <= MAX_TOP_K:
        return _error(f'top_k 必须是 1～{MAX_TOP_K} 之间的整数。')

    try:
        if not _active_user_exists(user_id):
            return _error('当前用户不可用，请重新登录后再检索知识库。')
        knowledge_base = KnowledgeBase.objects.filter(pk=knowledge_base_id).first()
        if knowledge_base is None:
            return _error('知识库不存在，请先调用 list_knowledge_bases 获取有效 ID。')

        try:
            config = get_effective_model_config(ModelType.EMBEDDING)
            with OpenAICompatibleEmbedder(config) as embedder:
                query_embedding = embedder.embed([query])[0]
                profile_hash = embedder.profile_hash
        except ModelConfigurationError:
            return _error('向量模型未配置或不可用，请联系管理员检查系统设置。')
        except EmbeddingError as exc:
            return _error(exc.safe_message)

        chunks = (
            KnowledgeDocumentChunk.objects.filter(
                document__knowledge_base_id=knowledge_base.id,
                document__status=KnowledgeDocument.Status.READY,
                ingestion_version=F('document__ingestion_version'),
                embedding_model_id=config.model_id,
                embedding_provider_id=config.provider_id,
                embedding_model_key=config.model_key,
                embedding_dimensions=config.dimensions,
                embedding_profile_hash=profile_hash,
            )
            .select_related('document')
            .annotate(distance=CosineDistance('embedding', query_embedding))
            .order_by('distance', 'document_id', 'chunk_index')[:top_k]
        )
        items = [
            {
                'document_id': chunk.document_id,
                'document_name': chunk.document.original_name,
                'chunk_index': chunk.chunk_index,
                'content': chunk.content,
                'source_meta': chunk.source_meta,
                'score': 1 - float(chunk.distance),
            }
            for chunk in chunks
        ]
        return {
            'status': 'success',
            'knowledge_base_id': knowledge_base.id,
            'knowledge_base_name': knowledge_base.name,
            'total': len(items),
            'items': items,
        }
    except DatabaseError:
        logger.exception(
            'Knowledge base vector search failed user_id=%s knowledge_base_id=%s',
            user_id,
            knowledge_base_id,
        )
        return _error('知识库检索暂时不可用，请稍后重试。')
