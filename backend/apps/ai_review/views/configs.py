from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from backend.api import ApiResponseMixin, ok

from ..models import CodeReviewConfigEntry
from ..serializers import ConfigEntryCreateSerializer, ConfigEntrySerializer
from ..services import (
    ReviewConfigConflictError,
    ReviewConfigValidationError,
    add_config_entry,
)


class ConfigEntryViewSet(
    ApiResponseMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """Code Review 全局评审 Skill 配置的列表、添加与移除。"""

    permission_classes = [IsAuthenticated]
    serializer_class = ConfigEntrySerializer
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        return CodeReviewConfigEntry.objects.select_related(
            'skill', 'skill__published_version'
        ).order_by('skill__name')

    def list(self, request, *args, **kwargs):
        serializer = self.get_serializer(self.get_queryset(), many=True)
        return ok(serializer.data)

    def create(self, request, *args, **kwargs):
        serializer = ConfigEntryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            entry = add_config_entry(
                serializer.validated_data['skill_name'],
                request.user,
            )
        except ReviewConfigValidationError as exc:
            raise ValidationError(str(exc)) from exc
        except ReviewConfigConflictError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
        return ok(ConfigEntrySerializer(entry).data, status_code=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.delete()
        return ok()
