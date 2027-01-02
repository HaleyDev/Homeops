"""Generic notification write and query services."""

from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from ..models import Notification, NotificationReadStatus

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
    recipient=None,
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
    if recipient is not None and not getattr(recipient, 'pk', None):
        raise ValueError('Notification recipient must be a saved user.')

    return Notification.objects.create(
        event_type=clean_type,
        title=clean_title,
        content=clean_content,
        actor=actor if getattr(actor, 'pk', None) else None,
        actor_name=resolve_user_display_name(actor),
        recipient=recipient,
        link=clean_link,
        extra_data=extra_data or {},
    )


def visible_notifications_for(user):
    """Notifications visible to a user: broadcast plus directed to the user."""
    return Notification.objects.filter(
        Q(recipient__isnull=True) | Q(recipient=user),
    )


def _annotate_is_read(queryset, user):
    read_exists = NotificationReadStatus.objects.filter(
        notification_id=OuterRef('pk'),
        user=user,
    )
    return queryset.annotate(is_read=Exists(read_exists))


def list_notifications(
    *,
    user,
    limit: int = 20,
    event_type: str | None = None,
    status: str | None = None,
):
    queryset = _annotate_is_read(
        visible_notifications_for(user),
        user,
    ).select_related('actor', 'recipient').order_by('-created_at', '-id')
    if event_type:
        queryset = queryset.filter(event_type=event_type)
    if status == Notification.STATUS_UNREAD:
        queryset = queryset.filter(is_read=False)
    elif status == Notification.STATUS_READ:
        queryset = queryset.filter(is_read=True)
    return list(queryset[:limit])


def mark_notification_read(notification_id: int, *, user) -> Notification | None:
    notification = (
        visible_notifications_for(user)
        .select_related('actor', 'recipient')
        .filter(pk=notification_id)
        .first()
    )
    if notification is None:
        return None
    NotificationReadStatus.objects.get_or_create(
        notification=notification,
        user=user,
    )
    notification.is_read = True
    return notification


def mark_all_notifications_read(*, user) -> int:
    unread_ids = list(
        visible_notifications_for(user)
        .exclude(read_statuses__user=user)
        .values_list('id', flat=True),
    )
    if not unread_ids:
        return 0
    with transaction.atomic():
        NotificationReadStatus.objects.bulk_create(
            [
                NotificationReadStatus(notification_id=item_id, user=user)
                for item_id in unread_ids
            ],
            ignore_conflicts=True,
        )
    return len(unread_ids)
