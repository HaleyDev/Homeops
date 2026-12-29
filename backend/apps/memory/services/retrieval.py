import logging

from django.db import DatabaseError
from django.db.models import F, Min, Q
from pgvector.django import CosineDistance

from apps.knowledge.embeddings import EmbeddingError, OpenAICompatibleEmbedder
from apps.system_setting.models import ModelType
from apps.system_setting.services import (
    ModelConfigurationError,
    get_effective_model_config,
)

from ..models import MemoryChunk, MemoryDocument
from .exceptions import MemoryServiceError
from .serialization import serialize_memory_item
from .validation import (
    validate_ids,
    validate_search_filters,
    validate_top_k_and_offset,
)

logger = logging.getLogger(__name__)

DEFAULT_TOP_K = 5
MAX_DISTANCE = 2.0


def _error(message, code='memory_error'):
    return {'status': 'error', 'code': code, 'error_message': message}


def _tag_or_query(field_prefix, tags):
    combined = Q()
    for tag in tags or []:
        combined |= Q(**{f'{field_prefix}__contains': [tag]})
    return combined


def _fetch_documents_in_order(document_ids):
    docs = MemoryDocument.objects.filter(pk__in=document_ids, status='active')
    by_id = {doc.id: doc for doc in docs}
    return [by_id[doc_id] for doc_id in document_ids if doc_id in by_id]


def search_memory_documents(
    *,
    query=None,
    tags=None,
    platform=None,
    top_k=DEFAULT_TOP_K,
    offset=0,
):
    try:
        cleaned_query, cleaned_tags, cleaned_platform = validate_search_filters(
            query, tags, platform
        )
        top_k, offset = validate_top_k_and_offset(top_k, offset)
    except MemoryServiceError as exc:
        return _error(exc.message, exc.code)

    try:
        if not cleaned_query:
            qs = MemoryDocument.objects.filter(status='active')
            if cleaned_tags:
                qs = qs.filter(_tag_or_query('tags', cleaned_tags))
            if cleaned_platform:
                qs = qs.filter(platform=cleaned_platform)
            docs = list(qs.order_by('-updated_at', '-id')[offset : offset + top_k])
            items = [serialize_memory_item(doc) for doc in docs]
            return {
                'status': 'success',
                'mode': 'filter',
                'total': len(items),
                'top_k': top_k,
                'offset': offset,
                'items': items,
            }

        try:
            config = get_effective_model_config(ModelType.EMBEDDING)
            with OpenAICompatibleEmbedder(config) as embedder:
                query_embedding = embedder.embed([cleaned_query])[0]
                profile_hash = embedder.profile_hash
        except ModelConfigurationError:
            logger.warning('Memory vector search failed: embedding model is not configured.')
            return _error(
                'Embedding model is not configured or unavailable. Please contact an administrator.',
                'memory_embedding_unavailable',
            )
        except EmbeddingError:
            logger.warning('Memory vector search failed: embedding service request failed.')
            return _error(
                'Embedding service request failed. Please try again later.',
                'memory_embedding_unavailable',
            )

        chunks = MemoryChunk.objects.filter(
            document__status='active',
            version=F('document__active_version'),
            embedding_profile_hash=profile_hash,
        )
        if cleaned_tags:
            chunks = chunks.filter(_tag_or_query('document__tags', cleaned_tags))
        if cleaned_platform:
            chunks = chunks.filter(document__platform=cleaned_platform)

        ranked = list(
            chunks.values('document_id')
            .annotate(best_distance=Min(CosineDistance('embedding', query_embedding)))
            .order_by('best_distance', 'document_id')[offset : offset + top_k]
        )
        ordered_ids = [row['document_id'] for row in ranked]
        docs_by_id = {
            doc.id: doc for doc in MemoryDocument.objects.filter(
                pk__in=ordered_ids, status='active'
            )
        }
        items = []
        for row in ranked:
            doc = docs_by_id.get(row['document_id'])
            if doc is None:
                continue
            score = max(0.0, 1.0 - float(row['best_distance']))
            items.append(serialize_memory_item(doc, score=score))

        return {
            'status': 'success',
            'mode': 'vector',
            'total': len(items),
            'top_k': top_k,
            'offset': offset,
            'items': items,
        }
    except DatabaseError:
        logger.exception('Memory search failed with database error.')
        return _error('Memory search is temporarily unavailable. Please retry later.')


def get_memory_documents(*, ids):
    try:
        cleaned_ids = validate_ids(ids)
    except MemoryServiceError as exc:
        return _error(exc.message, exc.code)

    try:
        docs = _fetch_documents_in_order(cleaned_ids)
        items = [serialize_memory_item(doc) for doc in docs]
        found_ids = {doc['id'] for doc in items}
        return {
            'status': 'success',
            'total': len(items),
            'items': items,
            'missing_ids': [doc_id for doc_id in cleaned_ids if doc_id not in found_ids],
        }
    except DatabaseError:
        logger.exception('Memory get failed with database error.')
        return _error('Memory documents could not be read. Please retry later.')
