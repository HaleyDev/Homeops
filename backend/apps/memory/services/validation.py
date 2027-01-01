from django.conf import settings

from .exceptions import MemoryServiceError

MAX_TAGS = 20
MAX_TAG_LENGTH = 50
MAX_TITLE_LENGTH = 200
MAX_PLATFORM_LENGTH = 128
MAX_QUERY_LENGTH = 1000
MIN_TOP_K = 1
MAX_TOP_K = 50
MAX_OFFSET = 100000
MAX_GET_IDS = 50


def validate_title(value):
    if not isinstance(value, str):
        raise MemoryServiceError('Title must be a string.')
    title = value.strip()
    if not title:
        raise MemoryServiceError('Title must not be empty.')
    if len(title) > MAX_TITLE_LENGTH:
        raise MemoryServiceError(
            f'Title must be at most {MAX_TITLE_LENGTH} characters long.'
        )
    return title


def validate_content(value):
    if not isinstance(value, str):
        raise MemoryServiceError('Content must be a string.')
    if not value.strip():
        raise MemoryServiceError('Content must not be empty.')
    if len(value) > settings.MEMORY_MAX_CONTENT_CHARS:
        raise MemoryServiceError(
            f'Content must be at most {settings.MEMORY_MAX_CONTENT_CHARS} characters long.'
        )
    return value


def normalize_tags(value):
    if value is None:
        return []
    if not isinstance(value, list):
        raise MemoryServiceError('Tags must be an array of strings.')
    cleaned = []
    for tag in value:
        if not isinstance(tag, str):
            raise MemoryServiceError('Each tag must be a string.')
        text = tag.strip()
        if not text:
            continue
        if len(text) > MAX_TAG_LENGTH:
            raise MemoryServiceError(
                f'Each tag must be at most {MAX_TAG_LENGTH} characters long.'
            )
        if text not in cleaned:
            cleaned.append(text)
    if len(cleaned) > MAX_TAGS:
        raise MemoryServiceError(
            f'At most {MAX_TAGS} tags are allowed.'
        )
    return cleaned


def normalize_platform(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise MemoryServiceError('Platform must be a string.')
    platform = value.strip()
    if len(platform) > MAX_PLATFORM_LENGTH:
        raise MemoryServiceError(
            f'Platform must be at most {MAX_PLATFORM_LENGTH} characters long.'
        )
    return platform


def validate_top_k_and_offset(top_k, offset):
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not MIN_TOP_K <= top_k <= MAX_TOP_K:
        raise MemoryServiceError(
            f'top_k must be an integer between {MIN_TOP_K} and {MAX_TOP_K}.'
        )
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= MAX_OFFSET:
        raise MemoryServiceError(
            f'offset must be an integer between 0 and {MAX_OFFSET}.'
        )
    return top_k, offset


def validate_search_filters(query, tags, platform):
    if query is not None and not isinstance(query, str):
        raise MemoryServiceError('query must be a string or null.')
    cleaned_query = query.strip() if isinstance(query, str) else ''
    if len(cleaned_query) > MAX_QUERY_LENGTH:
        raise MemoryServiceError(
            f'query must be at most {MAX_QUERY_LENGTH} characters long.'
        )

    cleaned_tags = None
    if tags is not None:
        cleaned_tags = normalize_tags(tags)
    cleaned_platform = normalize_platform(platform)

    if not cleaned_query and not cleaned_tags and not cleaned_platform:
        raise MemoryServiceError(
            'Provide a non-empty query or at least one non-empty tag or platform filter.'
        )
    return cleaned_query, cleaned_tags, cleaned_platform


def validate_ids(ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_GET_IDS:
        raise MemoryServiceError(
            f'ids must be an array containing 1 to {MAX_GET_IDS} positive integers.'
        )
    deduped = []
    for doc_id in ids:
        if isinstance(doc_id, bool) or not isinstance(doc_id, int) or doc_id < 1:
            raise MemoryServiceError(
                'Each id in ids must be a positive integer.'
            )
        if doc_id not in deduped:
            deduped.append(doc_id)
    return deduped
