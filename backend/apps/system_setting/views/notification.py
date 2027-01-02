from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from backend.api import ApiResponseMixin, ok

from ..serializers import NotificationQuerySerializer, NotificationSerializer
from ..services import (
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)


class NotificationListView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        query_serializer = NotificationQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        params = query_serializer.validated_data
        items = list_notifications(
            user=request.user,
            limit=params['limit'],
            event_type=params.get('event_type'),
            status=params.get('status'),
        )
        return ok({'items': NotificationSerializer(items, many=True).data})


class NotificationReadView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, pk):
        notification = mark_notification_read(pk, user=request.user)
        if notification is None:
            raise NotFound('Notification not found.')
        return ok({'item': NotificationSerializer(notification).data})


class NotificationMarkAllReadView(ApiResponseMixin, APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ['post', 'head', 'options']

    def post(self, request):
        updated = mark_all_notifications_read(user=request.user)
        return ok({'updated': updated})
