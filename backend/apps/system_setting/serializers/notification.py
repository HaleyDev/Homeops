from rest_framework import serializers

from ..models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    recipient_id = serializers.IntegerField(read_only=True, allow_null=True)
    recipient_name = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = [
            'id',
            'event_type',
            'status',
            'title',
            'content',
            'actor',
            'actor_name',
            'recipient_id',
            'recipient_name',
            'link',
            'extra_data',
            'created_at',
        ]
        read_only_fields = fields

    def get_status(self, obj) -> str:
        if getattr(obj, 'is_read', False):
            return Notification.STATUS_READ
        return Notification.STATUS_UNREAD

    def get_recipient_name(self, obj) -> str:
        recipient = getattr(obj, 'recipient', None)
        if obj.recipient_id is None or recipient is None:
            return ''
        first_name = (recipient.first_name or '').strip()
        username = (recipient.username or '').strip()
        return first_name or username


class NotificationQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=100, default=20)
    event_type = serializers.CharField(max_length=64, required=False)
    status = serializers.ChoiceField(
        choices=Notification.STATUS_CHOICES,
        required=False,
    )
