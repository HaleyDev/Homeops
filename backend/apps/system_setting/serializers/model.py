from rest_framework import serializers
from ..models import EMBEDDING_DIMENSIONS, LLMModel, ModelType
from .base import _validate_config


class LLMModelSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True)
    selection_categories = serializers.SerializerMethodField()

    class Meta:
        model = LLMModel
        fields = [
            "id",
            "provider",
            "provider_name",
            "model_key",
            "display_name",
            "model_type",
            "dimensions",
            "selection_categories",
            "parameters",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_selection_categories(self, obj):
        return [selection.category for selection in obj.selections.all()]

    def validate_parameters(self, value):
        return _validate_config(value)

    def validate(self, attrs):
        model_type = attrs.get(
            "model_type",
            self.instance.model_type if self.instance is not None else None,
        )
        dimensions = attrs.get(
            "dimensions",
            self.instance.dimensions if self.instance is not None else None,
        )
        if model_type == ModelType.EMBEDDING and dimensions != EMBEDDING_DIMENSIONS:
            raise serializers.ValidationError(
                {"dimensions": "Embedding models must use exactly 2048 dimensions."}
            )
        if model_type == ModelType.TEXT and dimensions is not None:
            raise serializers.ValidationError(
                {"dimensions": "Text models must not configure dimensions."}
            )
        if self.instance is None:
            return attrs
        if not self.instance.selections.exists():
            return attrs
        if attrs.get("is_active") is False:
            raise serializers.ValidationError(
                {
                    "is_active": (
                        "The currently selected model cannot be deactivated. "
                        "Change the selection first."
                    )
                }
            )
        if (
            "model_type" in attrs
            and attrs["model_type"] != self.instance.model_type
        ):
            raise serializers.ValidationError(
                {
                    "model_type": (
                        "The type of the currently selected model cannot be changed. "
                        "Change the selection first."
                    )
                }
            )
        provider = attrs.get("provider")
        if provider is not None and not provider.is_active:
            raise serializers.ValidationError(
                {
                    "provider": (
                        "The currently selected model cannot be assigned to an "
                        "inactive provider."
                    )
                }
            )
        return attrs
