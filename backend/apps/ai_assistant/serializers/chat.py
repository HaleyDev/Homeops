from rest_framework import serializers


class ChatRequestSerializer(serializers.Serializer):
    """入参校验: 非法 JSON / 缺字段 → 自动 400"""
    message = serializers.CharField()
    session_id = serializers.UUIDField()      # 会话必须先经 POST /sessions/ 创建
