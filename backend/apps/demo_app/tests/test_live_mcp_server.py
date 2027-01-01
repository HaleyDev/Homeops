import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from apps.accounts.services import create_user_api_key
from utils.testing import SafeTransactionTestCase

User = get_user_model()


class DemoMCPLiveServerTests(SafeTransactionTestCase):
    """Start a real uvicorn mcp_asgi process against Django's temp test DB and call it over HTTP."""

    def test_registered_demo_mcp_is_immediately_available_over_http(self):
        raw_key = self._run_live_server_checks()
        self.assertTrue(raw_key)

    def _free_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(('127.0.0.1', 0))
            return sock.getsockname()[1]

    def _run_live_server_checks(self):
        key_patch = patch.dict(
            os.environ,
            {
                'SYSTEM_SETTING_ENCRYPTION_KEY': Fernet.generate_key().decode(),
                'SYSTEM_SETTING_ENCRYPTION_KEY_VERSION': 'live-test',
            },
        )
        key_patch.start()
        self.addCleanup(key_patch.stop)

        user = User.objects.create_user(username='mcp-live-user', password='pass12345')
        _, plaintext_key = create_user_api_key(user=user, name='live-mcp-key')

        port = self._free_port()
        base_url = f'http://127.0.0.1:{port}'
        env = {
            **os.environ,
            'DJANGO_SETTINGS_MODULE': 'backend.settings',
            'POSTGRES_DB': settings.DATABASES['default']['NAME'],
        }
        log_file = tempfile.TemporaryFile()
        proc = subprocess.Popen(
            [
                sys.executable, '-m', 'uvicorn', 'mcp_asgi:app',
                '--host', '127.0.0.1', '--port', str(port), '--log-level', 'error',
            ],
            cwd='/homeops',
            env=env,
            stdout=log_file,
            stderr=log_file,
        )

        def stop_server():
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            log_file.close()

        self.addCleanup(stop_server)

        with httpx.Client(timeout=5.0) as client:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    log_file.seek(0)
                    self.fail(f'uvicorn exited early: {log_file.read().decode("utf-8", "replace")}')
                try:
                    if client.get(f'{base_url}/healthz').status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            else:
                self.fail('uvicorn healthz did not become ready within 20s')

            self.assertEqual(client.get(f'{base_url}/healthz').json(), {'status': 'ok'})

            list_payload = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}
            headers_json = {
                'Content-Type': 'application/json',
                'Accept': 'application/json, text/event-stream',
            }
            self.assertEqual(client.post(f'{base_url}/mcp/demo', json=list_payload, headers=headers_json).status_code, 401)
            self.assertEqual(
                client.post(
                    f'{base_url}/mcp/demo', json=list_payload,
                    headers={**headers_json, 'Authorization': 'Bearer some-jwt'},
                ).status_code,
                401,
            )
            self.assertEqual(
                client.post(
                    f'{base_url}/mcp/demo', json=list_payload,
                    headers={**headers_json, 'Authorization': 'Api-Key invalid.key'},
                ).status_code,
                401,
            )

            auth_headers = {**headers_json, 'Authorization': f'Api-Key {plaintext_key}'}
            # No exposure row exists in DB: registered demo domain is open with all tools.
            listed_raw = client.post(
                f'{base_url}/mcp/demo', json=list_payload, headers=auth_headers
            )
            self.assertEqual(listed_raw.status_code, 200, listed_raw.text)
            raw_names = {t['name'] for t in listed_raw.json()['result']['tools']}
            self.assertEqual(raw_names, {'echo_context', 'add_numbers', 'get_service_status'})

            self.assertEqual(
                client.post(
                    f'{base_url}/mcp/unregistered-domain',
                    json=list_payload, headers=auth_headers,
                ).status_code,
                404,
            )

            result_holder = asyncio.run(self._run_official_client(f'{base_url}/mcp/demo', plaintext_key))
            self.assertEqual(
                set(result_holder['tool_names']),
                {'echo_context', 'add_numbers', 'get_service_status'},
            )
            echo = result_holder['echo']
            self.assertEqual(echo['message'], 'live-http-test')
            self.assertEqual(echo['user_id'], user.id)
            self.assertEqual(echo['username'], 'mcp-live-user')
            self.assertEqual(echo['agent_label'], 'live-mcp-key')
            self.assertEqual(result_holder['sum'], 6.5)

        return plaintext_key

    async def _run_official_client(self, url, plaintext_key):
        http_client = create_mcp_http_client(headers={'Authorization': f'Api-Key {plaintext_key}'})
        async with http_client:
            async with streamable_http_client(url, http_client=http_client) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    init_result = await session.initialize()
                    assert init_result.server_info.name == 'demo', init_result.server_info
                    listed = await session.list_tools()
                    tool_names = [t.name for t in listed.tools]

                    echo_res = await session.call_tool('echo_context', {'message': 'live-http-test'})
                    echo = echo_res.structured_content

                    sum_res = await session.call_tool('add_numbers', {'a': 2.5, 'b': 4})
                    total = sum_res.structured_content['result']

                    return {'tool_names': tool_names, 'echo': echo, 'sum': total}
