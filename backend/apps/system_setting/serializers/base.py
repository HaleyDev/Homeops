from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from ..validators import validate_non_sensitive_config


def _validate_config(config):
    try:
        validate_non_sensitive_config(config)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(exc.messages) from exc
    return config
