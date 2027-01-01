from rest_framework import serializers

from apps.skill_hub.services import published_version

from ..models import CodeReviewConfigEntry


class ConfigEntrySerializer(serializers.ModelSerializer):
    skill_name = serializers.CharField(source='skill.name', read_only=True)
    description = serializers.SerializerMethodField()
    current_version = serializers.SerializerMethodField()

    class Meta:
        model = CodeReviewConfigEntry
        fields = [
            'id',
            'skill_name',
            'description',
            'current_version',
            'created_at',
        ]
        read_only_fields = fields

    def get_current_version(self, obj):
        published = published_version(obj.skill)
        return published.version if published else None

    def get_description(self, obj):
        published = published_version(obj.skill)
        return published.description if published else ''


class ConfigEntryCreateSerializer(serializers.Serializer):
    skill_name = serializers.CharField(max_length=64, allow_blank=False, trim_whitespace=True)
