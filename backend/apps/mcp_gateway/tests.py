from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from utils.mcp import get_registered_domain, get_registered_domains
from utils.mcp import registry as mcp_registry

from .services import list_registered_mcp_domains
from .tools import build_mcp_gateway_tools

User = get_user_model()

DEMO_DOMAIN_KEY = 'demo'


class MCPGatewayRegistryTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username='mcp-admin', password='pass12345', email='admin@example.com'
        )
        self.normal_user = User.objects.create_user(
            username='mcp-user', password='pass12345'
        )

    def test_autodiscover_imports_mcp_package_only_for_apps_and_once(self):
        app_configs = [
            SimpleNamespace(name='apps.fake_domain_app'),
            SimpleNamespace(name='django.contrib.auth'),
        ]
        imported = []

        def fake_import(name):
            imported.append(name)
            raise ModuleNotFoundError(f"No module named '{name}'", name=name)

        with patch.object(mcp_registry, '_discovered', False), patch(
            'django.apps.apps.get_app_configs', return_value=app_configs
        ), patch.object(mcp_registry.importlib, 'import_module', side_effect=fake_import):
            mcp_registry.autodiscover_mcp_domains()
            mcp_registry.autodiscover_mcp_domains()

        self.assertEqual(imported, ['apps.fake_domain_app.mcp'])

    def test_autodiscover_propagates_inner_import_error(self):
        app_configs = [SimpleNamespace(name='apps.broken_mcp_app')]

        def fake_import(name):
            raise ModuleNotFoundError(
                "No module named 'apps.broken_mcp_app.models'",
                name='apps.broken_mcp_app.models',
            )

        with patch.object(mcp_registry, '_discovered', False), patch(
            'django.apps.apps.get_app_configs', return_value=app_configs
        ), patch.object(mcp_registry.importlib, 'import_module', side_effect=fake_import):
            with self.assertRaises(ModuleNotFoundError):
                mcp_registry.autodiscover_mcp_domains()

    def test_real_demo_domain_auto_registered(self):
        domain_keys = {item.domain_key for item in get_registered_domains()}
        self.assertIn(DEMO_DOMAIN_KEY, domain_keys)
        domain = get_registered_domain(DEMO_DOMAIN_KEY)
        public = domain.as_public_dict()
        self.assertEqual(public['url_path'], '/mcp/demo')
        self.assertEqual(
            {tool['name'] for tool in public['tools']},
            {'echo_context', 'get_service_status', 'add_numbers'},
        )
        self.assertIsNotNone(domain.app_factory)

    def test_registered_domains_are_exposed_directly_from_registry(self):
        items = list_registered_mcp_domains()
        demo = next(item for item in items if item['domain_key'] == DEMO_DOMAIN_KEY)
        self.assertEqual(demo['url_path'], '/mcp/demo')
        self.assertEqual(
            {tool['name'] for tool in demo['tools']},
            {'echo_context', 'get_service_status', 'add_numbers'},
        )

    def test_list_endpoint_permissions_and_payload(self):
        url_list = '/api/mcp-gateway/domains/'

        anon_client = APIClient()
        self.assertIn(anon_client.get(url_list).status_code, (401, 403))

        normal_client = APIClient()
        normal_client.force_authenticate(user=self.normal_user)
        self.assertEqual(normal_client.get(url_list).status_code, 403)

        admin_client = APIClient()
        admin_client.force_authenticate(user=self.superuser)
        resp = admin_client.get(url_list)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['code'], 0)
        domains = {item['domain_key']: item for item in resp.data['data']}
        self.assertIn(DEMO_DOMAIN_KEY, domains)
        self.assertEqual(domains[DEMO_DOMAIN_KEY]['url_path'], '/mcp/demo')
        self.assertEqual(len(domains[DEMO_DOMAIN_KEY]['tools']), 3)

    def test_old_exposure_write_endpoint_is_removed(self):
        admin_client = APIClient()
        admin_client.force_authenticate(user=self.superuser)
        resp = admin_client.patch(
            f'/api/mcp-gateway/domains/{DEMO_DOMAIN_KEY}/exposure/',
            data={'enabled': False},
            format='json',
        )
        self.assertEqual(resp.status_code, 404)


class MCPToolTests(TestCase):
    def setUp(self):
        self.list_mcp_apps, self.list_mcp_app_methods = build_mcp_gateway_tools(SimpleNamespace(id=1))

    def test_list_mcp_apps_returns_summaries_without_tool_details(self):
        result = self.list_mcp_apps()
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['total'], len(result['items']))
        demo = next(item for item in result['items'] if item['domain_key'] == DEMO_DOMAIN_KEY)
        self.assertEqual(demo['url_path'], '/mcp/demo')
        self.assertEqual(demo['tool_count'], 3)
        self.assertNotIn('tools', demo)

    def test_list_mcp_app_methods_returns_methods_of_domain(self):
        result = self.list_mcp_app_methods('  demo  ')
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['domain_key'], DEMO_DOMAIN_KEY)
        self.assertEqual(result['url_path'], '/mcp/demo')
        self.assertEqual(result['total'], 3)
        self.assertEqual(
            {item['name'] for item in result['methods']},
            {'echo_context', 'get_service_status', 'add_numbers'},
        )
        for item in result['methods']:
            self.assertIn('description', item)

    def test_list_mcp_app_methods_unknown_or_blank_domain(self):
        missing = self.list_mcp_app_methods('does-not-exist')
        self.assertEqual(missing['status'], 'error')
        self.assertIn(DEMO_DOMAIN_KEY, missing['available_domain_keys'])

        blank = self.list_mcp_app_methods('   ')
        self.assertEqual(blank['status'], 'error')
