"""Generic notification write and query services."""

from ..models import Notification

EVENT_TYPE_MEMORY_CREATED = 'memory.created'
EVENT_TYPE_KNOWLEDGE_DOCUMENT_UPLOADED = 'knowledge.document_uploaded'
NOTIFICATION_STATUSES = (Notification.STATUS_UNREAD, Notification.STATUS_READ)


def resolve_user_display_name(user) -> str:
    if user is None or not getattr(user, 'pk', None):
        return ''
    first_name = (getattr(user, 'first_name', '') or '').strip()
    username = (getattr(user, 'username', '') or '').strip()
    return first_name or username


def create_notification(
    *,
    event_type: str,
    title: str,
    content: str = '',
    actor=None,
    link: str = '',
    extra_data: dict | None = None,
) -> Notification:
    clean_type = (event_type or '').strip()
    clean_title = (title or '').strip()
    clean_content = content or ''
    clean_link = link or ''
    if not clean_type or len(clean_type) > 64:
        raise ValueError('Notification event_type must be 1-64 characters.')
    if not clean_title or len(clean_title) > 200:
        raise ValueError('Notification title must be 1-200 characters.')
    if len(clean_content) > 500:
        raise ValueError('Notification content must be at most 500 characters.')
    if len(clean_link) > 500:
        raise ValueError('Notification link must be at most 500 characters.')

    return Notification.objects.create(
        event_type=clean_type,
        title=clean_title,
        content=clean_content,
        actor=actor if getattr(actor, 'pk', None) else None,
        actor_name=resolve_user_display_name(actor),
        link=clean_link,
        extra_data=extra_data or {},
    )


def list_notifications(
    *,
    limit: int = 20,
    event_type: str | None = None,
    status: str | None = None,
):
    queryset = Notification.objects.order_by('-created_at', '-id')
    if event_type:
        queryset = queryset.filter(event_type=event_type)
    if status:
        queryset = queryset.filter(status=status)
    return queryset[:limit]


def mark_notification_read(notification_id: int) -> Notification | None:
    notification = Notification.objects.filter(pk=notification_id).first()
    if notification is None:
        return None
    if notification.status != Notification.STATUS_READ:
        notification.status = Notification.STATUS_READ
        notification.save(update_fields=['status'])
    return notification


def mark_all_notifications_read() -> int:
    return Notification.objects.filter(
        status=Notification.STATUS_UNREAD,
    ).update(status=Notification.STATUS_READ)
