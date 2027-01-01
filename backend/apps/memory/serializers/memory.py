from django.conf import settings
from rest_framework import serializers

from ..models import MemoryDocument
from ..services import get_edit_locks_map

MAX_TAGS_PER_MEMORY = 20
MAX_TAG_LENGTH = 50


class MemoryDocumentSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(
        source='owner_user.username',
        read_only=True,
    )
    is_editing = serializers.SerializerMethodField()
    editing_by = serializers.SerializerMethodField()
    editing_by_user_id = serializers.SerializerMethodField()
    lock_token = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=False,
        max_length=64,
        trim_whitespace=False,
    )

    class Meta:
        model = MemoryDocument
        fields = (
            'id',
            'title',
            'content',
            'tags',
            'platform',
            'scope',
            'owner_user',
            'owner_username',
            'version',
            'active_version',
            'vectorization_status',
            'chunk_count',
            'error_message',
            'is_editing',
            'editing_by',
            'editing_by_user_id',
            'lock_token',
            'created_at',
            'updated_at',
        )
        read_only_fields = (
            'scope',
            'owner_user',
            'version',
            'active_version',
            'vectorization_status',
            'chunk_count',
            'error_message',
            'is_editing',
            'editing_by',
            'editing_by_user_id',
            'created_at',
            'updated_at',
        )

    def _lock_info(self, obj):
        locks = self.context.get('edit_locks')
        if locks is None:
            locks = get_edit_locks_map([obj.id])
        return locks.get(obj.id) or {}

    def get_is_editing(self, obj):
        return bool(self._lock_info(obj))

    def get_editing_by(self, obj):
        return self._lock_info(obj).get('username') or None

    def get_editing_by_user_id(self, obj):
        return self._lock_info(obj).get('user_id') or None

    def validate(self, attrs):
        if self.instance is not None and not attrs.get('lock_token'):
            raise serializers.ValidationError(
                {'lock_token': 'lock_token is required to edit a memory.'}
            )
        return attrs

    def validate_title(self, value):
        title = value.strip()
        if not title:
            raise serializers.ValidationError('Title must not be empty.')
        if len(title) > 200:
            raise serializers.ValidationError(
                'Title must be at most 200 characters long.'
            )
        return title

    def validate_content(self, value):
        if not value.strip():
            raise serializers.ValidationError('Content must not be empty.')
        if len(value) > settings.MEMORY_MAX_CONTENT_CHARS:
            raise serializers.ValidationError(
                f'Content must be at most {settings.MEMORY_MAX_CONTENT_CHARS} characters long.'
            )
        return value

    def validate_tags(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError('Tags must be an array of strings.')
        cleaned = []
        for tag in value:
            if not isinstance(tag, str):
                raise serializers.ValidationError(
                    'Each tag must be a string.'
                )
            text = tag.strip()
            if not text:
                continue
            if len(text) > MAX_TAG_LENGTH:
                raise serializers.ValidationError(
                    f'Each tag must be at most {MAX_TAG_LENGTH} characters long.'
                )
            if text not in cleaned:
                cleaned.append(text)
        if len(cleaned) > MAX_TAGS_PER_MEMORY:
            raise serializers.ValidationError(
                f'At most {MAX_TAGS_PER_MEMORY} tags are allowed per memory.'
            )
        return cleaned

    def validate_platform(self, value):
        if value is None:
            return ''
        platform = value.strip()
        if len(platform) > 128:
            raise serializers.ValidationError(
                'Platform must be at most 128 characters long.'
            )
        return platform
