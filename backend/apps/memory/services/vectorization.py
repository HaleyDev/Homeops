import logging

from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.db import DatabaseError, transaction

from apps.knowledge.chunking import (
    ChunkingError,
    ChunkLimitError,
    EmptyDocumentError,
    split_text,
)
from apps.knowledge.embeddings import EmbeddingError, OpenAICompatibleEmbedder
from apps.system_setting.models import ModelType
from apps.system_setting.services import (
    ModelConfigurationError,
    get_effective_model_config,
)

from ..models import MemoryChunk, MemoryDocument
from .edit_lock import ensure_edit_lock_free
from .exceptions import MemoryConflict, MemoryTaskDispatchFailed

logger = logging.getLogger(__name__)

DISPATCH_ERROR = 'Failed to dispatch the vectorization task. Please try again later.'


class MemoryStateChanged(Exception):
    pass


def request_memory_vectorization(document_id):
    ensure_edit_lock_free(document_id)
    with transaction.atomic():
        document = MemoryDocument.objects.select_for_update().get(
            pk=document_id,
            status='active',
        )
        if document.vectorization_status == (
            MemoryDocument.VectorizationStatus.PROCESSING
        ):
            raise MemoryConflict()
        document.vectorization_status = (
            MemoryDocument.VectorizationStatus.PROCESSING
        )
        document.error_message = ''
        document.save(update_fields=('vectorization_status', 'error_message', 'updated_at'))
        target_version = document.version

    from apps.memory.tasks import dispatch_memory_vectorization

    if not dispatch_memory_vectorization(document_id, target_version):
        now_doc = MemoryDocument.objects.filter(
            pk=document_id,
            version=target_version,
            vectorization_status=MemoryDocument.VectorizationStatus.PROCESSING,
        )
        now_doc.update(
            vectorization_status=MemoryDocument.VectorizationStatus.FAILED,
            error_message=DISPATCH_ERROR,
        )
        raise MemoryTaskDispatchFailed()

    return MemoryDocument.objects.get(pk=document_id)


def process_memory_document(
    document_id,
    target_version,
    *,
    embedder_factory=OpenAICompatibleEmbedder,
):
    document = MemoryDocument.objects.filter(
        pk=document_id,
        version=target_version,
        status='active',
        vectorization_status=MemoryDocument.VectorizationStatus.PROCESSING,
    ).first()
    if document is None:
        return False

    try:
        config = get_effective_model_config(ModelType.EMBEDDING)
        chunks = split_text(
            document.content,
            chunk_size=settings.MEMORY_CHUNK_SIZE,
            overlap=settings.MEMORY_CHUNK_OVERLAP,
            max_chunks=settings.MEMORY_MAX_CHUNKS,
        )
        if not chunks:
            raise EmptyDocumentError()

        chunk_models = []
        with embedder_factory(config) as embedder:
            for batch_start in range(
                0, len(chunks), settings.MEMORY_EMBEDDING_BATCH_SIZE
            ):
                batch = chunks[
                    batch_start : batch_start
                    + settings.MEMORY_EMBEDDING_BATCH_SIZE
                ]
                vectors = embedder.embed([chunk.content for chunk in batch])
                for chunk, vector in zip(batch, vectors, strict=True):
                    chunk_models.append(
                        MemoryChunk(
                            document_id=document_id,
                            version=target_version,
                            chunk_index=len(chunk_models),
                            content=chunk.content,
                            source_meta=chunk.source_meta,
                            embedding=vector,
                            embedding_model_id=config.model_id,
                            embedding_profile_hash=embedder.profile_hash,
                        )
                    )
            profile_hash = embedder.profile_hash

        with transaction.atomic():
            current = MemoryDocument.objects.select_for_update().get(
                pk=document_id
            )
            if (
                current.version != target_version
                or current.vectorization_status
                != MemoryDocument.VectorizationStatus.PROCESSING
            ):
                raise MemoryStateChanged()
            current.chunks.all().delete()
            MemoryChunk.objects.bulk_create(chunk_models, batch_size=100)
            current.active_version = target_version
            current.chunk_count = len(chunk_models)
            current.vectorization_status = (
                MemoryDocument.VectorizationStatus.READY
            )
            current.error_message = ''
            current.save(
                update_fields=(
                    'active_version',
                    'chunk_count',
                    'vectorization_status',
                    'error_message',
                    'updated_at',
                )
            )
        logger.info(
            'Memory document vectorized: document_id=%s version=%s chunks=%s profile=%s',
            document_id,
            target_version,
            len(chunk_models),
            profile_hash,
        )
        return True
    except MemoryStateChanged:
        logger.info(
            'Memory vectorization discarded after content change: document_id=%s version=%s',
            document_id,
            target_version,
        )
        return False
    except MemoryDocument.DoesNotExist:
        return False
    except Exception as exc:
        mark_failed(document_id, target_version, _safe_error_message(exc))
        logger.error(
            'Memory vectorization failed: document_id=%s version=%s error=%s',
            document_id,
            target_version,
            type(exc).__name__,
        )
        return False


def mark_failed(document_id, target_version, message):
    MemoryDocument.objects.filter(
        pk=document_id,
        version=target_version,
        vectorization_status=MemoryDocument.VectorizationStatus.PROCESSING,
    ).update(
        vectorization_status=MemoryDocument.VectorizationStatus.FAILED,
        error_message=message[:500],
    )


def _safe_error_message(exc):
    if isinstance(exc, ModelConfigurationError):
        return 'Embedding model is not configured or unavailable. Please check system settings.'
    if isinstance(exc, EmptyDocumentError):
        return 'Memory content is empty after normalization.'
    if isinstance(exc, ChunkLimitError):
        return 'Memory content exceeds the maximum number of chunks.'
    if isinstance(exc, ChunkingError):
        return 'Memory chunking configuration is invalid.'
    if isinstance(exc, EmbeddingError):
        return 'Embedding service request failed. Please retry vectorization.'
    if isinstance(exc, SoftTimeLimitExceeded):
        return 'Vectorization task timed out. Please retry.'
    if isinstance(exc, DatabaseError):
        return 'Failed to save vector data. Please retry.'
    return 'Memory vectorization failed. Please retry.'
