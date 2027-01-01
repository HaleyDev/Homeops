from rest_framework import serializers
from ..models import CodeReviewRun


class CodeReviewRunCreateSerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(min_value=1)

    class Meta:
        model = CodeReviewRun
        fields = [
            'id',
            'status',
            'project_id',
            'ref',
            'sha',
            'checkout_sha',
            'commit_message',
            'commit_author',
            'created_at',
            'skills',
        ]
        read_only_fields = ['id', 'status', 'created_at', 'skills']


class CodeReviewRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodeReviewRun
        fields = [
            'id',
            'status',
            'error_message',
            'created_at',
            'updated_at',
            'started_at',
            'finished_at',
            'skills',
        ]
        read_only_fields = fields


class CodeReviewRunResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodeReviewRun
        fields = [
            'id',
            'status',
            'summary',
            'suggestions',
            'findings',
            'finished_at',
            'skills',
        ]
        read_only_fields = fields
