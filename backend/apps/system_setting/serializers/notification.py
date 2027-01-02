from rest_framework import serializers

from ..models import Notification


class NotificationSerializer(serializers.ModelSerializer):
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
            'link',
            'extra_data',
            'created_at',
        ]
        read_only_fields = fields


class NotificationQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=100, default=20)
    event_type = serializers.CharField(max_length=64, required=False)
    status = serializers.ChoiceField(
        choices=Notification.STATUS_CHOICES,
        required=False,
    )
