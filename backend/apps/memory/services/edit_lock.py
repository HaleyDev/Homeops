import json
import logging
import uuid

from django.conf import settings
from redis import Redis
from redis.exceptions import RedisError

from ..models import MemoryDocument
from .exceptions import MemoryEditLockConflict, MemoryEditLockUnavailable

logger = logging.getLogger(__name__)

LOCK_KEY_PREFIX = 'memory:edit:doc:'

RENEW_SCRIPT = (
    "local raw = redis.call('get', KEYS[1]) "
    'if not raw then return 0 end '
    "if cjson.decode(raw)['token'] == ARGV[1] then "
    "return redis.call('expire', KEYS[1], tonumber(ARGV[2])) "
    'else return 0 end'
)

RELEASE_SCRIPT = (
    "local raw = redis.call('get', KEYS[1]) "
    'if not raw then return 0 end '
    "if cjson.decode(raw)['token'] == ARGV[1] then "
    "return redis.call('del', KEYS[1]) "
    'else return 0 end'
)

_redis_client = None


def _get_redis_client():
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis.from_url(
            settings.MEMORY_EDIT_LOCK_REDIS_URL,
            decode_responses=True,
            socket_timeout=5,
            socket_connect_timeout=3,
        )
    return _redis_client


def edit_lock_key(document_id):
    return f'{LOCK_KEY_PREFIX}{document_id}'


def _loads_payload(raw):
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get('token') else None


def _read_payload_strict(document_id):
    try:
        raw = _get_redis_client().get(edit_lock_key(document_id))
    except RedisError as exc:
        logger.error(
            'Memory edit lock read failed: document_id=%s error=%s',
            document_id,
            type(exc).__name__,
        )
        raise MemoryEditLockUnavailable() from exc
    return _loads_payload(raw)


def acquire_edit_lock(*, document, user):
    if document.vectorization_status == MemoryDocument.VectorizationStatus.PROCESSING:
        raise MemoryEditLockConflict(
            'Memory is currently being vectorized and cannot be edited. Please try again after vectorization finishes.'
        )

    token = uuid.uuid4().hex
    payload = json.dumps(
        {
            'token': token,
            'user_id': user.id,
            'username': user.username,
        },
        ensure_ascii=False,
    )
    ttl = settings.MEMORY_EDIT_LOCK_TTL_SECONDS
    try:
        acquired = _get_redis_client().set(
            edit_lock_key(document.id),
            payload,
            nx=True,
            ex=ttl,
        )
    except RedisError as exc:
        logger.error(
            'Memory edit lock acquire failed: document_id=%s error=%s',
            document.id,
            type(exc).__name__,
        )
        raise MemoryEditLockUnavailable() from exc

    if not acquired:
        holder = _read_payload_strict(document.id)
        holder_name = holder.get('username') if holder else None
        if holder_name:
            raise MemoryEditLockConflict(
                f'Memory is currently being edited by {holder_name}. Please wait until the editing session ends.'
            )
        raise MemoryEditLockConflict()

    current_status = (
        MemoryDocument.objects.filter(pk=document.id, status='active')
        .values_list('vectorization_status', flat=True)
        .first()
    )
    if current_status in (None, MemoryDocument.VectorizationStatus.PROCESSING):
        release_edit_lock(document_id=document.id, token=token)
        raise MemoryEditLockConflict(
            'Memory is currently being vectorized and cannot be edited. Please try again after vectorization finishes.'
        )

    return {'lock_token': token, 'expires_in': ttl}


def renew_edit_lock(*, document_id, token):
    ttl = settings.MEMORY_EDIT_LOCK_TTL_SECONDS
    try:
        renewed = _get_redis_client().eval(
            RENEW_SCRIPT,
            1,
            edit_lock_key(document_id),
            token,
            ttl,
        )
    except RedisError as exc:
        logger.error(
            'Memory edit lock renew failed: document_id=%s error=%s',
            document_id,
            type(exc).__name__,
        )
        raise MemoryEditLockUnavailable() from exc

    if int(renewed) != 1:
        raise MemoryEditLockConflict(
            'Your editing session has expired or been released. Please close the editor and reopen it.'
        )
    return {'expires_in': ttl}


def release_edit_lock(*, document_id, token):
    if not token:
        return False
    try:
        released = _get_redis_client().eval(
            RELEASE_SCRIPT,
            1,
            edit_lock_key(document_id),
            token,
        )
        return int(released) == 1
    except RedisError as exc:
        logger.warning(
            'Memory edit lock release failed: document_id=%s error=%s',
            document_id,
            type(exc).__name__,
        )
        return False


def verify_edit_lock(*, document_id, token):
    if not token:
        return False
    payload = _read_payload_strict(document_id)
    return bool(payload and payload.get('token') == token)


def ensure_edit_lock_free(document_id):
    if _read_payload_strict(document_id):
        raise MemoryEditLockConflict(
            'This memory is locked for editing. Please try again after the editor is closed.'
        )


def get_edit_locks_map(document_ids):
    ids = list(document_ids)
    if not ids:
        return {}
    try:
        client = _get_redis_client()
        pipeline = client.pipeline(transaction=False)
        for document_id in ids:
            pipeline.get(edit_lock_key(document_id))
        raws = pipeline.execute()
    except RedisError as exc:
        logger.warning(
            'Memory edit lock batch read failed: count=%s error=%s',
            len(ids),
            type(exc).__name__,
        )
        return {}

    result = {}
    for document_id, raw in zip(ids, raws, strict=True):
        payload = _loads_payload(raw)
        if payload:
            result[document_id] = payload
    return result
