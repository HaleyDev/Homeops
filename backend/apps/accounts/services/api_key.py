import structlog
from django.db import IntegrityError, transaction
from rest_framework.exceptions import APIException, ValidationError
from apps.system_setting.crypto import (
    APIKeyEncryptionError,
    decrypt_api_key,
    encrypt_api_key,
)
from ..models import UserApiKey


logger = structlog.get_logger(__name__)


class UserApiKeyAuthError(Exception):
    """Raised when a plaintext User API Key fails validation."""

    def __init__(self, reason: str, message: str, prefix: str = ''):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.prefix = prefix


def authenticate_user_api_key(raw_key: str) -> UserApiKey:
    """Validate a plaintext key and return its UserApiKey (shared with MCP middleware)."""
    prefix = (raw_key or '').partition('.')[0]
    api_key = (
        UserApiKey.objects.get_usable_keys()
        .select_related('user')
        .filter(prefix=prefix)
        .first()
    )

    if api_key is None or not api_key.is_valid(raw_key):
        reason, message = 'invalid_key', 'Invalid API key.'
    elif not api_key.is_active:
        reason, message = 'key_disabled', 'API key is disabled.'
    elif api_key.has_expired:
        reason, message = 'key_expired', 'API key has expired.'
    elif not api_key.user.is_active:
        reason, message = 'user_disabled', 'User account is disabled.'
    else:
        return api_key

    logger.warning(
        'user_api_key_auth_failed',
        reason=reason,
        key_prefix=prefix[:8],
    )
    raise UserApiKeyAuthError(reason, message, prefix)


def create_user_api_key(*, user, name, expiry_date=None) -> tuple[UserApiKey, str]:
    """签发 API Key 并加密落库，返回 (模型实例, 明文 Key)

    明文 Key 只在返回值中出现一次，不落库、不写日志；库里保存 SHA-512 哈希
    （基类 hashed_key）与 Fernet 密文（key_ciphertext）。
    """
    obj = UserApiKey(user=user, name=name, expiry_date=expiry_date)
    plaintext = UserApiKey.objects.assign_key(obj)

    try:
        ciphertext, _ = encrypt_api_key(plaintext)
    except APIKeyEncryptionError as exc:
        logger.error(
            'user_api_key_crypto_failed',
            operation='encrypt',
            key_prefix=obj.prefix,
        )
        raise APIException('API key encryption is unavailable.') from exc

    obj.key_ciphertext = ciphertext
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError as exc:
        raise ValidationError('API key collision, please retry.') from exc

    logger.info('user_api_key_created', key_prefix=obj.prefix, user_id=user.id)
    return obj, plaintext


def decrypt_user_api_key(api_key_obj: UserApiKey) -> str:
    """解密还原明文 Key（供超管 reveal 接口按需读取）"""
    try:
        return decrypt_api_key(api_key_obj.key_ciphertext)
    except APIKeyEncryptionError as exc:
        logger.error(
            'user_api_key_crypto_failed',
            operation='decrypt',
            key_prefix=api_key_obj.prefix,
        )
        raise APIException('API key decryption is unavailable.') from exc
