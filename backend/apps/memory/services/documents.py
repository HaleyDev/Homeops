import hashlib
import logging

from django.db import transaction

from ..models import MemoryDocument
from .edit_lock import (
    ensure_edit_lock_free,
    release_edit_lock,
    verify_edit_lock,
)
from .exceptions import MemoryEditLockConflict

logger = logging.getLogger(__name__)


def _record_memory_created_notification(document_id, title, platform, actor):
    try:
        from apps.system_setting.services import (
            EVENT_TYPE_MEMORY_CREATED,
            create_notification,
            resolve_user_display_name,
        )

        actor_name = resolve_user_display_name(actor) or '系统'
        create_notification(
            event_type=EVENT_TYPE_MEMORY_CREATED,
            title='记忆录入',
            content=f'{actor_name} 录入了共享记忆「{title}」',
            actor=actor,
            link='/agent-center/memory',
            extra_data={'memory_id': document_id, 'platform': platform},
        )
    except Exception as exc:
        logger.warning(
            'Memory notification write failed: memory_id=%s error=%s',
            document_id,
            exc,
            exc_info=True,
        )


def compute_content_hash(content):
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


def create_memory_document(*, user, validated_data):
    with transaction.atomic():
        document = MemoryDocument.objects.create(
            owner_user=user,
            title=validated_data['title'],
            content=validated_data['content'],
            content_hash=compute_content_hash(validated_data['content']),
            tags=validated_data.get('tags') or [],
            platform=validated_data.get('platform') or '',
            scope=MemoryDocument._meta.get_field('scope').default,
            version=1,
            active_version=0,
            vectorization_status=MemoryDocument.VectorizationStatus.PENDING,
        )
        transaction.on_commit(
            lambda: _record_memory_created_notification(
                document.id,
                document.title,
                document.platform,
                user,
            )
        )
        return document


def can_manage_memory(user, document):
    return bool(
        user
        and getattr(user, 'is_authenticated', True)
        and (user.is_superuser or document.owner_user_id == user.id)
    )


def update_document_fields(current, validated_data):
    update_fields = ['updated_at']
    content_changed = False

    if 'title' in validated_data:
        current.title = validated_data['title']
        update_fields.append('title')
    if 'tags' in validated_data and validated_data['tags'] is not None:
        current.tags = validated_data['tags']
        update_fields.append('tags')
    if 'platform' in validated_data and validated_data['platform'] is not None:
        current.platform = validated_data['platform']
        update_fields.append('platform')

    new_content = validated_data.get('content')
    if new_content is not None and new_content != current.content:
        content_changed = True
        current.content = new_content
        current.content_hash = compute_content_hash(new_content)
        current.version += 1
        current.vectorization_status = (
            MemoryDocument.VectorizationStatus.PENDING
        )
        current.error_message = ''
        update_fields.extend(
            (
                'content',
                'content_hash',
                'version',
                'vectorization_status',
                'error_message',
            )
        )

    current.save(update_fields=update_fields)
    return content_changed


def update_memory_document(*, document, validated_data, lock_token=None):
    if not verify_edit_lock(document_id=document.pk, token=lock_token):
        raise MemoryEditLockConflict(
            'Your editing session is invalid or has expired. Please close the editor and reopen it.'
        )

    with transaction.atomic():
        current = MemoryDocument.objects.select_for_update().get(pk=document.pk)
        if current.vectorization_status == MemoryDocument.VectorizationStatus.PROCESSING:
            raise MemoryEditLockConflict(
                'Memory is currently being vectorized and cannot be edited. Please try again after vectorization finishes.'
            )
        update_document_fields(current, validated_data)

    release_edit_lock(document_id=document.pk, token=lock_token)
    return current


def delete_memory_document(document):
    ensure_edit_lock_free(document.pk)
    with transaction.atomic():
        document.delete()
