from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from ..crypto import APIKeyEncryptionError, encrypt_api_key
from ..models import LLMProvider
from ..validators import validate_base_url
from .base import _validate_config


class LLMProviderSerializer(serializers.ModelSerializer):
    api_key = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        trim_whitespace=False,
    )
    clear_api_key = serializers.BooleanField(
        write_only=True,
        required=False,
        default=False,
    )
    api_key_configured = serializers.SerializerMethodField()

    class Meta:
        model = LLMProvider
        fields = [
            "id",
            "name",
            "slug",
            "protocol",
            "base_url",
            "api_key",
            "clear_api_key",
            "api_key_configured",
            "is_active",
            "extra_config",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_api_key_configured(self, obj):
        return bool(obj.api_key_ciphertext)

    def validate_base_url(self, value):
        try:
            validate_base_url(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value

    def validate_extra_config(self, value):
        return _validate_config(value)

    def validate(self, attrs):
        raw_key = attrs.get("api_key", "")
        clear_key = attrs.get("clear_api_key", False)
        if clear_key and raw_key:
            raise serializers.ValidationError(
                {"api_key": "A new API key cannot be set while clearing the existing key."}
            )
        if self.instance is None and not raw_key:
            raise serializers.ValidationError(
                {"api_key": "An API key is required for an LLM provider."}
            )
        if (
            self.instance is not None
            and attrs.get("is_active") is False
            and self.instance.models.filter(selections__isnull=False).exists()
        ):
            raise serializers.ValidationError(
                {
                    "is_active": (
                        "This provider contains the currently selected model. "
                        "Change the selection first."
                    )
                }
            )
        return attrs

    def create(self, validated_data):
        raw_key = validated_data.pop("api_key")
        validated_data.pop("clear_api_key", False)
        try:
            ciphertext, version = encrypt_api_key(raw_key)
        except APIKeyEncryptionError as exc:
            raise serializers.ValidationError(
                {
                    "api_key": (
                        "The API key encryption service is not configured correctly. "
                        "Contact an administrator."
                    )
                }
            ) from exc
        validated_data["api_key_ciphertext"] = ciphertext
        validated_data["api_key_version"] = version
        return super().create(validated_data)

    def update(self, instance, validated_data):
        raw_key = validated_data.pop("api_key", "")
        clear_key = validated_data.pop("clear_api_key", False)
        if clear_key:
            instance.api_key_ciphertext = ""
            instance.api_key_version = ""
        elif raw_key:
            try:
                ciphertext, version = encrypt_api_key(raw_key)
            except APIKeyEncryptionError as exc:
                raise serializers.ValidationError(
                    {
                        "api_key": (
                            "The API key encryption service is not configured correctly. "
                            "Contact an administrator."
                        )
                    }
                ) from exc
            instance.api_key_ciphertext = ciphertext
            instance.api_key_version = version
        return super().update(instance, validated_data)
