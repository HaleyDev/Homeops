import logging

from celery import shared_task
from django.conf import settings

from .services.vectorization import process_memory_document

logger = logging.getLogger(__name__)


def vectorization_task_id(document_id, target_version):
    return f'memory.document.vectorize:{document_id}:{target_version}'


def dispatch_memory_vectorization(document_id, target_version):
    try:
        vectorize_memory_document.apply_async(
            kwargs={
                'document_id': document_id,
                'target_version': target_version,
            },
            task_id=vectorization_task_id(document_id, target_version),
            queue='knowledge',
        )
        return True
    except Exception as exc:
        logger.error(
            'Memory vectorization task dispatch failed: document_id=%s version=%s error=%s',
            document_id,
            target_version,
            type(exc).__name__,
        )
        return False


@shared_task(
    bind=True,
    name='memory.document.vectorize',
    acks_late=True,
    reject_on_worker_lost=True,
    soft_time_limit=settings.MEMORY_TASK_SOFT_TIME_LIMIT,
    time_limit=settings.MEMORY_TASK_TIME_LIMIT,
)
def vectorize_memory_document(self, document_id, target_version):
    return process_memory_document(document_id, target_version)
