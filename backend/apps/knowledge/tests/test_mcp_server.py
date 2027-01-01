import asyncio
from contextlib import AsyncExitStack
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from apps.accounts.services import UserApiKeyAuthError
from apps.knowledge.mcp.server import create_streamable_app
from utils.mcp import build_mcp_root_app
from utils.mcp.registry import get_registered_domain

AUTH_HEADERS = {
    'Accept': 'application/json, text/event-stream',
    'Content-Type': 'application/json',
}


class KnowledgeMCPServerTests(SimpleTestCase):
    def test_knowledge_domain_is_registered(self):
        domain = get_registered_domain('knowledge')
        self.assertIsNotNone(domain)
        self.assertEqual(domain.app_factory, create_streamable_app)
        self.assertEqual(
            {tool.name for tool in domain.tools},
            {'list_knowledge_bases', 'knowledge_search'},
        )
        self.assertTrue(all(tool.read_only for tool in domain.tools))

    def test_mcp_endpoint_lists_and_calls_knowledge_tools_with_user_context(self):
        asyncio.run(self._run_flow())

    async def _run_flow(self):
        user = SimpleNamespace(id=42, is_active=True)
        fake_key = SimpleNamespace(user=user, name='ops-key')

        def authenticator(token):
            if token == 'good-key':
                return fake_key
            raise UserApiKeyAuthError('invalid_key', 'Invalid API key.')

        subapp = create_streamable_app()
        list_return = {
            'status': 'success',
            'total': 1,
            'items': [{'id': 7, 'name': '运维手册', 'description': '', 'ready_document_count': 2}],
        }
        search_return = {
            'status': 'success',
            'knowledge_base_id': 7,
            'knowledge_base_name': '运维手册',
            'total': 0,
            'items': [],
        }
        with (
            patch('utils.mcp.auth.authenticate_user_api_key', side_effect=authenticator),
            patch(
                'apps.knowledge.services.list_knowledge_bases',
                return_value=list_return,
            ) as list_service,
            patch(
                'apps.knowledge.services.search_knowledge',
                return_value=search_return,
            ) as search_service,
        ):
            app = build_mcp_root_app({'knowledge': subapp})
            async with AsyncExitStack() as stack:
                await stack.enter_async_context(subapp.router.lifespan_context(subapp))
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url='http://mcp.internal',
                ) as client:
                    payload_init = {
                        'jsonrpc': '2.0',
                        'id': 1,
                        'method': 'initialize',
                        'params': {
                            'protocolVersion': '2025-03-26',
                            'capabilities': {},
                            'clientInfo': {'name': 'test', 'version': '1'},
                        },
                    }
                    no_key = await client.post(
                        '/mcp/knowledge',
                        json=payload_init,
                        headers=AUTH_HEADERS,
                    )
                    self.assertEqual(no_key.status_code, 401)

                    auth = {**AUTH_HEADERS, 'Authorization': 'Api-Key good-key'}
                    init = await client.post(
                        '/mcp/knowledge',
                        json=payload_init,
                        headers=auth,
                    )
                    self.assertEqual(init.status_code, 200, init.text)

                    listed = await client.post(
                        '/mcp/knowledge',
                        json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}},
                        headers=auth,
                    )
                    self.assertEqual(listed.status_code, 200, listed.text)
                    tools = listed.json()['result']['tools']
                    self.assertEqual(
                        {tool['name'] for tool in tools},
                        {'list_knowledge_bases', 'knowledge_search'},
                    )
                    search_schema = next(
                        tool['inputSchema'] for tool in tools
                        if tool['name'] == 'knowledge_search'
                    )
                    self.assertNotIn('user_id', search_schema['properties'])
                    self.assertNotIn('user', search_schema['properties'])
                    self.assertEqual(
                        set(search_schema.get('required', [])),
                        {'knowledge_base_id', 'query'},
                    )

                    listed_bases = await client.post(
                        '/mcp/knowledge',
                        json={
                            'jsonrpc': '2.0',
                            'id': 3,
                            'method': 'tools/call',
                            'params': {'name': 'list_knowledge_bases', 'arguments': {}},
                        },
                        headers=auth,
                    )
                    self.assertEqual(listed_bases.status_code, 200, listed_bases.text)
                    self.assertEqual(
                        listed_bases.json()['result']['structuredContent'],
                        list_return,
                    )
                    list_service.assert_called_once_with(42)

                    searched = await client.post(
                        '/mcp/knowledge',
                        json={
                            'jsonrpc': '2.0',
                            'id': 4,
                            'method': 'tools/call',
                            'params': {
                                'name': 'knowledge_search',
                                'arguments': {
                                    'knowledge_base_id': 7,
                                    'query': '数据库备份',
                                    'top_k': 3,
                                },
                            },
                        },
                        headers=auth,
                    )
                    self.assertEqual(searched.status_code, 200, searched.text)
                    self.assertEqual(
                        searched.json()['result']['structuredContent'],
                        search_return,
                    )
                    search_service.assert_called_once_with(42, 7, '数据库备份', 3)
