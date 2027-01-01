from copy import deepcopy
from dataclasses import dataclass, field
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from ..crypto import APIKeyEncryptionError, decrypt_api_key
from ..models import (
    EMBEDDING_DIMENSIONS,
    LLMModel,
    LLMModelSelection,
    LLMProvider,
    ModelType,
    SelectionCategory,
)
from ..validators import validate_base_url, validate_non_sensitive_config


class ModelConfigurationError(Exception):
    """A safe, user-facing error for an unusable runtime model selection."""


class SelectionError(Exception):
    """A model selection could not be changed."""


@dataclass(frozen=True)
class EffectiveModelConfig:
    model_id: int
    provider_id: int
    model_key: str
    model_type: str
    protocol: str
    base_url: str
    dimensions: int | None
    api_key: str = field(repr=False)
    parameters: dict = field(default_factory=dict)
    extra_config: dict = field(default_factory=dict)


def _selection_label(category: SelectionCategory) -> str:
    return {
        SelectionCategory.TEXT: "text model",
        SelectionCategory.EMBEDDING: "embedding model",
        SelectionCategory.CODE: "code model",
    }[category]


def _coerce_selection_category(
    category: SelectionCategory | ModelType | str,
) -> SelectionCategory:
    try:
        return SelectionCategory(category)
    except ValueError as exc:
        raise ModelConfigurationError("Unsupported model type.") from exc


def _expected_model_type(category: SelectionCategory) -> ModelType:
    if category == SelectionCategory.EMBEDDING:
        return ModelType.EMBEDDING
    return ModelType.TEXT


def _supports_protocol(category: SelectionCategory, protocol: str) -> bool:
    if category == SelectionCategory.CODE:
        return protocol in {
            LLMProvider.Protocol.OPENAI_COMPATIBLE,
            LLMProvider.Protocol.ANTHROPIC_COMPATIBLE,
        }
    return protocol == LLMProvider.Protocol.OPENAI_COMPATIBLE


def get_effective_model_config(
    model_type: SelectionCategory | ModelType | str,
) -> EffectiveModelConfig:
    """Resolve and validate one immutable configuration snapshot per consumer turn."""

    category = _coerce_selection_category(model_type)
    label = _selection_label(category)
    expected_type = _expected_model_type(category)
    try:
        selection = LLMModelSelection.objects.select_related("model__provider").get(
            category=category.value
        )
    except LLMModelSelection.DoesNotExist as exc:
        raise ModelConfigurationError(
            f"{label.capitalize()} is not configured. Contact an administrator."
        ) from exc
    except LLMModelSelection.MultipleObjectsReturned as exc:
        raise ModelConfigurationError(
            f"The current {label} configuration is invalid. Contact an administrator."
        ) from exc

    model = selection.model
    provider = model.provider
    if (
        model.model_type != expected_type.value
        or not model.is_active
        or not provider.is_active
        or not _supports_protocol(category, provider.protocol)
        or not provider.api_key_ciphertext
    ):
        raise ModelConfigurationError(
            f"The current {label} configuration is unavailable. Contact an administrator."
        )

    if (
        expected_type == ModelType.EMBEDDING
        and model.dimensions != EMBEDDING_DIMENSIONS
    ) or (expected_type == ModelType.TEXT and model.dimensions is not None):
        raise ModelConfigurationError(
            f"The current {label} configuration is unavailable. Contact an administrator."
        )

    try:
        validate_base_url(provider.base_url)
        validate_non_sensitive_config(provider.extra_config)
        validate_non_sensitive_config(model.parameters)
        api_key = decrypt_api_key(provider.api_key_ciphertext)
    except (ValidationError, APIKeyEncryptionError) as exc:
        raise ModelConfigurationError(
            f"The current {label} configuration is unavailable. Contact an administrator."
        ) from exc
    if not api_key:
        raise ModelConfigurationError(
            f"The current {label} configuration is unavailable. Contact an administrator."
        )

    return EffectiveModelConfig(
        model_id=model.id,
        provider_id=provider.id,
        model_key=model.model_key,
        model_type=model.model_type,
        protocol=provider.protocol,
        base_url=provider.base_url,
        dimensions=model.dimensions,
        api_key=api_key,
        parameters=deepcopy(model.parameters),
        extra_config=deepcopy(provider.extra_config),
    )


def select_model(
    category: SelectionCategory | ModelType | str, model_id: int
) -> LLMModel:
    try:
        selection_category = SelectionCategory(category)
    except ValueError as exc:
        raise SelectionError("Unsupported model category.") from exc
    expected_type = _expected_model_type(selection_category)

    try:
        with transaction.atomic():
            model = (
                LLMModel.objects.select_for_update()
                .select_related("provider")
                .get(pk=model_id)
            )
            if model.model_type != expected_type.value:
                raise SelectionError(
                    "The selected model type does not match the selection category."
                )
            if (
                expected_type == ModelType.EMBEDDING
                and model.dimensions != EMBEDDING_DIMENSIONS
            ) or (expected_type == ModelType.TEXT and model.dimensions is not None):
                raise SelectionError("The model dimensions configuration is invalid.")
            if not model.is_active or not model.provider.is_active:
                raise SelectionError("An inactive model or provider cannot be selected.")
            if not _supports_protocol(selection_category, model.provider.protocol):
                raise SelectionError(
                    "The provider protocol does not support the selection category."
                )
            selection, created = LLMModelSelection.objects.select_for_update().get_or_create(
                category=selection_category.value,
                defaults={"model": model},
            )
            if not created and selection.model_id != model.id:
                selection.model = model
                selection.save(update_fields=["model", "updated_at"])
            return model
    except LLMModel.DoesNotExist as exc:
        raise SelectionError("Model not found.") from exc
    except IntegrityError as exc:
        raise SelectionError(
            "The model selection changed concurrently. Refresh and try again."
        ) from exc


def clear_selection(category: SelectionCategory | ModelType | str) -> None:
    try:
        selection_category = SelectionCategory(category)
    except ValueError as exc:
        raise SelectionError("Unsupported model category.") from exc
    with transaction.atomic():
        LLMModelSelection.objects.select_for_update().filter(
            category=selection_category.value
        ).delete()
