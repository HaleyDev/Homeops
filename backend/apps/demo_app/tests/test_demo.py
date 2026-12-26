import inspect
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.demo_app import services
from apps.demo_app.tools import build_demo_tools


class DemoAppTests(SimpleTestCase):
    def test_services_no_side_effects(self):
        user = SimpleNamespace(id=7, username='tester')
        echoed = services.echo_context(user=user, message='hi', agent_label='k')
        self.assertEqual(echoed['message'], 'hi')
        self.assertEqual(echoed['username'], 'tester')
        self.assertEqual(echoed['agent_label'], 'k')

        all_status = services.get_service_status()
        self.assertEqual(all_status['status'], 'success')
        self.assertEqual(all_status['total'], 4)
        one = services.get_service_status(service='redis')
        self.assertEqual(one['services'][0]['name'], 'redis')
        missing = services.get_service_status(service='nope')
        self.assertEqual(missing['code'], 'demo_service_not_found')

        self.assertEqual(services.add_numbers(a=1.5, b=2.0)['result'], 3.5)

    def test_local_tools_hide_identity_and_call_services(self):
        user = SimpleNamespace(id=11, username='local-user')
        tools = build_demo_tools(user)
        self.assertEqual(len(tools), 3)
        for fn in tools:
            self.assertNotIn('user', inspect.signature(fn).parameters)
        self.assertEqual(tools[0](message='local')['user_id'], 11)
        self.assertEqual(tools[2](a=2, b=4)['result'], 6)
