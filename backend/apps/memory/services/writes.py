import logging

from django.db import DatabaseError, transaction
from rest_framework.exceptions import APIException

from ..models import MemoryDocument
from .documents import (
    can_manage_memory,
    create_memory_document,
    update_document_fields,
)
from .edit_lock import ensure_edit_lock_free
from .exceptions import (
    MemoryEditLockConflict,
    MemoryEditLockUnavailable,
    MemoryServiceError,
)
from .serialization import serialize_memory_item
from .vectorization import request_memory_vectorization
from .validation import (
    normalize_platform,
    normalize_tags,
    validate_content,
    validate_title,
)

logger = logging.getLogger(__name__)

PENDING_OR_FAILED_STATUSES = (
    MemoryDocument.VectorizationStatus.PENDING,
    MemoryDocument.VectorizationStatus.FAILED,
)


def _error(message, code='memory_error'):
    return {'status': 'error', 'code': code, 'error_message': message}


def _api_error_message(exc):
    detail = getattr(exc, 'detail', None)
    if isinstance(detail, dict):
        return str(detail.get('error') or detail.get('detail') or exc.default_detail)
    return str(detail or getattr(exc, 'default_detail', '') or 'Memory operation failed.')


def _auto_vectorize(document_id):
    try:
        request_memory_vectorization(document_id)
        return True
    except APIException as exc:
        logger.warning(
            'Automatic memory vectorization was not dispatched: document_id=%s error=%s',
            document_id,
            type(exc).__name__,
        )
        return False


def _build_update_payload(title, content, tags, platform):
    provided = {
        'title': title,
        'content': content,
        'tags': tags,
        'platform': platform,
    }
    if all(value is None for value in provided.values()):
        raise MemoryServiceError('Provide at least one field to update.')

    validated = {}
    if title is not None:
        validated['title'] = validate_title(title)
    if content is not None:
        validated['content'] = validate_content(content)
    if tags is not None:
        validated['tags'] = normalize_tags(tags)
    if platform is not None:
        validated['platform'] = normalize_platform(platform)
    return validated


def create_memory_for_agent(*, user, title, content, tags=None, platform=None):
    try:
        validated = {
            'title': validate_title(title),
            'content': validate_content(content),
            'tags': normalize_tags(tags),
            'platform': normalize_platform(platform),
        }
    except MemoryServiceError as exc:
        return _error(exc.message, exc.code)

    try:
        document = create_memory_document(user=user, validated_data=validated)
    except DatabaseError:
        logger.exception('Agent memory creation failed with database error.')
        return _error('Failed to create memory. Please try again later.', 'memory_database_error')

    _auto_vectorize(document.id)
    document.refresh_from_db()
    return {
        'status': 'success',
        'item': serialize_memory_item(document, include_error=True),
    }


def update_memory_for_agent(
    *,
    user,
    document_id,
    title=None,
    content=None,
    tags=None,
    platform=None,
):
    if isinstance(document_id, bool) or not isinstance(document_id, int) or document_id < 1:
        return _error('id must be a positive integer.')

    try:
        validated = _build_update_payload(title, content, tags, platform)
    except MemoryServiceError as exc:
        return _error(exc.message, exc.code)

    try:
        existing = MemoryDocument.objects.filter(
            pk=document_id, status='active'
        ).first()
        if existing is None:
            return _error('Memory document not found.', 'memory_not_found')
        if not can_manage_memory(user, existing):
            return _error(
                'Only the owner or an administrator can modify this memory.',
                'memory_permission_denied',
            )

        with transaction.atomic():
            current = MemoryDocument.objects.select_for_update().filter(
                pk=document_id, status='active'
            ).first()
            if current is None:
                return _error('Memory document not found.', 'memory_not_found')
            ensure_edit_lock_free(document_id)
            if current.vectorization_status == (
                MemoryDocument.VectorizationStatus.PROCESSING
            ):
                return _error(
                    'Memory is currently being vectorized and cannot be edited. Please try again after vectorization finishes.',
                    'memory_vectorization_in_progress',
                )
            content_changed = update_document_fields(current, validated)

        needs_vector = (
            content_changed
            or current.vectorization_status in PENDING_OR_FAILED_STATUSES
            or current.active_version == 0
        )
        if needs_vector:
            _auto_vectorize(current.pk)

        current.refresh_from_db()
        return {
            'status': 'success',
            'item': serialize_memory_item(current, include_error=True),
        }
    except MemoryEditLockConflict as exc:
        return {
            'status': 'locked',
            'code': exc.default_code,
            'error_message': _api_error_message(exc),
        }
    except MemoryEditLockUnavailable as exc:
        return _error(_api_error_message(exc), exc.default_code)
    except DatabaseError:
        logger.exception('Agent memory update failed with database error.')
        return _error('Failed to update memory. Please try again later.', 'memory_database_error')
