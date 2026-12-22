import structlog
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_api_key.permissions import KeyParser

from .models import UserApiKey

logger = structlog.get_logger(__name__)


class UserApiKeyAuthentication(BaseAuthentication):
    """API Key 认证类

    解析请求头 Authorization: Api-Key <key>，校验通过后返回绑定的 User，
    由 DRF 自动赋值 request.user 与 request.auth（request.auth 为 UserApiKey 实例）。
    未携带 Api-Key（如 Bearer JWT）时返回 None，交由认证链后续处理。
    """

    key_parser = KeyParser()

    def authenticate(self, request):
        raw_key = self.key_parser.get(request)
        if not raw_key:
            return None

        # 明文 Key 格式为 "<8位prefix>.<32位secret>"，先用 prefix 走唯一索引定位候选记录
        prefix = raw_key.partition('.')[0]
        api_key = (
            UserApiKey.objects.get_usable_keys()
            .select_related('user')
            .filter(prefix=prefix)
            .first()
        )

        if api_key is None or not api_key.is_valid(raw_key):
            self._log_failure('invalid_key', prefix)
            raise AuthenticationFailed('Invalid API key.')
        if not api_key.is_active:
            self._log_failure('key_disabled', prefix)
            raise AuthenticationFailed('API key is disabled.')
        if api_key.has_expired:
            self._log_failure('key_expired', prefix)
            raise AuthenticationFailed('API key has expired.')
        if not api_key.user.is_active:
            self._log_failure('user_disabled', prefix)
            raise AuthenticationFailed('User account is disabled.')

        return api_key.user, api_key

    @staticmethod
    def _log_failure(reason: str, prefix: str) -> None:
        # 401 属于预期客户端错误，记 WARNING 即可；严禁记录明文 Key、密文或完整请求头
        logger.warning(
            'user_api_key_auth_failed',
            reason=reason,
            key_prefix=prefix[:8],
        )
