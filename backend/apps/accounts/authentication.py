from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_api_key.permissions import KeyParser

from .services import UserApiKeyAuthError, authenticate_user_api_key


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

        try:
            api_key = authenticate_user_api_key(raw_key)
        except UserApiKeyAuthError as exc:
            raise AuthenticationFailed(exc.message) from exc
        return api_key.user, api_key
