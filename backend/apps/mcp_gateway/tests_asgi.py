import asyncio
from contextlib import AsyncExitStack
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from apps.accounts.services import UserApiKeyAuthError
from apps.demo_app.mcp.server import create_streamable_app
from utils.mcp import build_mcp_root_app

AUTH_HEADERS = {
    'Accept': 'application/json, text/event-stream',
    'Content-Type': 'application/json',
}


class MCPTransportEndToEndTests(SimpleTestCase):
    def test_registered_demo_domain_is_open_to_all_tools_with_api_key(self):
        asyncio.run(self._run_flow())

    async def _run_flow(self):
        user = SimpleNamespace(id=42, is_authenticated=True)
        fake_key = SimpleNamespace(user=user, name='ops-key')

        def authenticator(token):
            if token == 'good-key':
                return fake_key
            raise UserApiKeyAuthError('invalid_key', 'Invalid API key.')

        subapp = create_streamable_app()
        with patch('utils.mcp.auth.authenticate_user_api_key', side_effect=authenticator):
            app = build_mcp_root_app({'demo': subapp})
            async with AsyncExitStack() as stack:
                await stack.enter_async_context(subapp.router.lifespan_context(subapp))
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url='http://mcp.internal') as client:
                    self.assertEqual((await client.get('/healthz')).status_code, 200)

                    payload_init = {
                        'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                        'params': {
                            'protocolVersion': '2025-03-26',
                            'capabilities': {},
                            'clientInfo': {'name': 'test', 'version': '1'},
                        },
                    }
                    no_key = await client.post('/mcp/demo', json=payload_init, headers=AUTH_HEADERS)
                    self.assertEqual(no_key.status_code, 401)
                    self.assertEqual(no_key.headers.get('www-authenticate'), 'Api-Key')

                    bearer = await client.post(
                        '/mcp/demo', json=payload_init,
                        headers={**AUTH_HEADERS, 'Authorization': 'Bearer jwt-token'},
                    )
                    self.assertEqual(bearer.status_code, 401)

                    bad_key = await client.post(
                        '/mcp/demo', json=payload_init,
                        headers={**AUTH_HEADERS, 'Authorization': 'Api-Key wrong'},
                    )
                    self.assertEqual(bad_key.status_code, 401)

                    auth = {**AUTH_HEADERS, 'Authorization': 'Api-Key good-key'}
                    # Bare path without trailing slash must work directly (no 307).
                    init = await client.post('/mcp/demo', json=payload_init, headers=auth)
                    self.assertEqual(init.status_code, 200, init.text)

                    listed = await client.post(
                        '/mcp/demo',
                        json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}},
                        headers=auth,
                    )
                    self.assertEqual(listed.status_code, 200, listed.text)
                    names = {t['name'] for t in listed.json()['result']['tools']}
                    self.assertEqual(names, {'echo_context', 'add_numbers', 'get_service_status'})

                    # Every registered tool can be called immediately.
                    status_res = await client.post(
                        '/mcp/demo',
                        json={
                            'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                            'params': {'name': 'get_service_status', 'arguments': {'service': 'redis'}},
                        },
                        headers=auth,
                    )
                    self.assertEqual(status_res.status_code, 200, status_res.text)
                    services = status_res.json()['result']['structuredContent']['services']
                    self.assertEqual(services[0]['name'], 'redis')

                    called = await client.post(
                        '/mcp/demo',
                        json={
                            'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
                            'params': {'name': 'echo_context', 'arguments': {'message': 'hello-mcp'}},
                        },
                        headers=auth,
                    )
                    self.assertEqual(called.status_code, 200, called.text)
                    structured = called.json()['result']['structuredContent']
                    self.assertEqual(structured['message'], 'hello-mcp')
                    self.assertEqual(structured['user_id'], 42)
                    self.assertEqual(structured['agent_label'], 'ops-key')

                    summed = await client.post(
                        '/mcp/demo',
                        json={
                            'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
                            'params': {'name': 'add_numbers', 'arguments': {'a': 2, 'b': 3}},
                        },
                        headers=auth,
                    )
                    self.assertEqual(summed.json()['result']['structuredContent']['result'], 5)

                    # Unregistered domain is never mounted.
                    unmounted = await client.post(
                        '/mcp/not-registered', json=payload_init, headers=auth
                    )
                    self.assertEqual(unmounted.status_code, 404)
