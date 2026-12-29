import asyncio
from contextlib import AsyncExitStack
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from apps.accounts.services import UserApiKeyAuthError
from apps.memory.mcp.server import create_streamable_app
from utils.mcp import build_mcp_root_app

AUTH_HEADERS = {
    'Accept': 'application/json, text/event-stream',
    'Content-Type': 'application/json',
}


class MemoryMcpTransportTests(SimpleTestCase):
    def test_memory_domain_protocol_and_api_key_auth(self):
        asyncio.run(self._run_flow())

    async def _run_flow(self):
        user = SimpleNamespace(id=42, is_active=True, is_authenticated=True)
        fake_key = SimpleNamespace(user=user, name='ops-key')

        def authenticator(token):
            if token == 'good-key':
                return fake_key
            raise UserApiKeyAuthError('invalid_key', 'Invalid API key.')

        fake_search = {
            'status': 'success',
            'mode': 'filter',
            'total': 1,
            'top_k': 5,
            'offset': 0,
            'items': [{'id': 3, 'title': 'Runbook', 'content': 'Full body'}],
        }
        subapp = create_streamable_app()
        with (
            patch('utils.mcp.auth.authenticate_user_api_key', side_effect=authenticator),
            patch('apps.memory.mcp.server.services.search_memory_documents', return_value=fake_search) as mock_search,
        ):
            app = build_mcp_root_app({'memory': subapp})
            async with AsyncExitStack() as stack:
                await stack.enter_async_context(subapp.router.lifespan_context(subapp))
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url='http://mcp.internal') as client:
                    payload_init = {
                        'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                        'params': {
                            'protocolVersion': '2025-03-26',
                            'capabilities': {},
                            'clientInfo': {'name': 'test', 'version': '1'},
                        },
                    }
                    self.assertEqual(
                        (await client.post('/mcp/memory', json=payload_init, headers=AUTH_HEADERS)).status_code,
                        401,
                    )
                    self.assertEqual(
                        (await client.post('/mcp/memory', json=payload_init, headers={**AUTH_HEADERS, 'Authorization': 'Bearer jwt'})).status_code,
                        401,
                    )
                    auth = {**AUTH_HEADERS, 'Authorization': 'Api-Key good-key'}
                    init = await client.post('/mcp/memory', json=payload_init, headers=auth)
                    self.assertEqual(init.status_code, 200, init.text)

                    listed = await client.post(
                        '/mcp/memory',
                        json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}},
                        headers=auth,
                    )
                    self.assertEqual(listed.status_code, 200, listed.text)
                    tools = {t['name']: t for t in listed.json()['result']['tools']}
                    self.assertEqual(set(tools), {'search_memory', 'get_memory', 'create_memory', 'update_memory'})
                    self.assertNotIn('query', tools['search_memory']['inputSchema'].get('required', []))

                    called = await client.post(
                        '/mcp/memory',
                        json={
                            'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                            'params': {'name': 'search_memory', 'arguments': {'tags': ['postgres']}},
                        },
                        headers=auth,
                    )
                    self.assertEqual(called.status_code, 200, called.text)
                    structured = called.json()['result']['structuredContent']
                    self.assertEqual(structured, fake_search)
                    mock_search.assert_called_once()
