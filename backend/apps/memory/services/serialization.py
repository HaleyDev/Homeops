def serialize_memory_item(document, *, score=None, include_error=False):
    data = {
        'id': document.id,
        'title': document.title,
        'content': document.content,
        'tags': list(document.tags or []),
        'platform': document.platform,
        'scope': document.scope,
        'version': document.version,
        'active_version': document.active_version,
        'vectorization_status': document.vectorization_status,
        'chunk_count': document.chunk_count,
        'score': round(float(score), 6) if score is not None else None,
        'updated_at': document.updated_at.isoformat(),
    }
    if include_error:
        data['error_message'] = document.error_message
    return data
