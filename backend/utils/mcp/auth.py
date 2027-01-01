import json
from collections.abc import Callable

from asgiref.sync import sync_to_async

from apps.accounts.services import UserApiKeyAuthError, authenticate_user_api_key

from .context import MCPRequestContext, reset_current_mcp_context, set_current_mcp_context


def _extract_api_key_token(scope) -> str | None:
    raw_header = b''
    for name, value in scope.get('headers', []):
        if name.lower() == b'authorization':
            raw_header = value
            break
    if not raw_header:
        return None
    header = raw_header.decode('latin-1')
    scheme, sep, token = header.strip().partition(' ')
    token = token.strip()
    if scheme.lower() != 'api-key' or not sep or not token:
        return None
    if any(ch.isspace() for ch in token):
        return None
    return token


async def _send_json_response(send: Callable, status_code: int, payload: dict, extra_headers=None) -> None:
    body = json.dumps(payload).encode('utf-8')
    headers = [
        (b'content-type', b'application/json'),
        (b'content-length', str(len(body)).encode('ascii')),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({'type': 'http.response.start', 'status': status_code, 'headers': headers})
    await send({'type': 'http.response.body', 'body': body})


class ApiKeyAuthMiddleware:
    """Pure ASGI middleware accepting only HomeOps ``Authorization: Api-Key``."""

    def __init__(self, app, authenticator=None):
        self.app = app
        self.authenticator = authenticator

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope.get('path', '').startswith('/mcp/'):
            await self.app(scope, receive, send)
            return

        token = _extract_api_key_token(scope)
        if token is None:
            await _send_json_response(
                send,
                401,
                {'error': 'Valid HomeOps Api-Key is required.'},
                extra_headers=[(b'www-authenticate', b'Api-Key')],
            )
            return

        authenticator = self.authenticator or authenticate_user_api_key
        try:
            api_key = await sync_to_async(authenticator, thread_sensitive=True)(token)
        except UserApiKeyAuthError as exc:
            await _send_json_response(
                send,
                401,
                {'error': exc.message},
                extra_headers=[(b'www-authenticate', b'Api-Key')],
            )
            return

        context_token = set_current_mcp_context(
            MCPRequestContext(
                user=api_key.user,
                api_key=api_key,
                default_agent_label=api_key.name or '',
            )
        )
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_mcp_context(context_token)
