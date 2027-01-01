from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers
from ..models import UserApiKey


User = get_user_model()


class UserApiKeyCreateSerializer(serializers.Serializer):
    """签发 API Key 入参"""

    user_id = serializers.IntegerField(min_value=1, required=False)
    name = serializers.CharField(max_length=50, trim_whitespace=True, allow_blank=False)
    expiry_date = serializers.DateTimeField(required=False, allow_null=True)

    def validate_user_id(self, value):
        if not User.objects.filter(pk=value).exists():
            raise serializers.ValidationError('User does not exist.')
        return value

    def validate_expiry_date(self, value):
        if value is not None and value <= timezone.now():
            raise serializers.ValidationError('Expiry date must be in the future.')
        return value


class UserApiKeyStatusSerializer(serializers.Serializer):
    """启用/停用开关入参（幂等）"""

    is_active = serializers.BooleanField(required=True, allow_null=False)


class UserApiKeyRenewSerializer(serializers.Serializer):
    """续签入参：只更新过期时间，不改变启停开关"""

    expiry_date = serializers.DateTimeField(required=True, allow_null=False)

    def validate_expiry_date(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError('Expiry date must be in the future.')
        return value


class UserApiKeySerializer(serializers.ModelSerializer):
    """API Key 只读输出（不含明文、密文、哈希与内部主键）"""

    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    is_usable = serializers.SerializerMethodField()

    class Meta:
        model = UserApiKey
        fields = (
            'prefix',
            'name',
            'user_id',
            'username',
            'is_active',
            'expiry_date',
            'created',
            'is_usable',
        )

    def get_is_usable(self, obj) -> bool:
        return bool(obj.is_active and not obj.has_expired and obj.user.is_active)
