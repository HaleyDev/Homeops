from types import SimpleNamespace
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from google.adk.tools.function_tool import FunctionTool

from apps.memory.agent import create_memory_agent
from apps.memory.models import MemoryDocument
from apps.memory.tools import create_memory, get_memory, search_memory, update_memory

from .fake_redis import FakeRedis


def _ctx(user_id):
    return SimpleNamespace(user_id=str(user_id))


class MemoryLocalToolsTests(TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        patcher = patch(
            'apps.memory.services.edit_lock._get_redis_client',
            return_value=self.fake_redis,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        User = get_user_model()
        self.owner = User.objects.create_user(username='mem-tool-owner', password='pw')
        self.other = User.objects.create_user(username='mem-tool-other', password='pw')

        vec_patcher = patch(
            'apps.memory.services.writes.request_memory_vectorization',
            return_value=None,
        )
        vec_patcher.start()
        self.addCleanup(vec_patcher.stop)

    def test_tool_context_is_hidden_from_model_schema(self):
        for fn in (search_memory, get_memory, create_memory, update_memory):
            decl = FunctionTool(func=fn)._get_declaration()
            props = decl.parameters_json_schema['properties']
            self.assertNotIn('tool_context', props)
            self.assertNotIn('user_id', props)
            self.assertNotIn('user', props)

    def test_create_binds_context_user_and_get_and_filter_search_work(self):
        ctx = _ctx(self.owner.id)
        created = async_to_sync(create_memory)(
            title='MinIO 换盘手册',
            content='完整正文：先 umount 再换盘',
            tags=['minio'],
            platform='minio-01',
            tool_context=ctx,
        )
        self.assertEqual(created['status'], 'success')
        doc_id = created['item']['id']
        self.assertEqual(created['item']['version'], 1)
        doc = MemoryDocument.objects.get(pk=doc_id)
        self.assertEqual(doc.owner_user_id, self.owner.id)

        got = async_to_sync(get_memory)(ids=[doc_id, 999999], tool_context=ctx)
        self.assertEqual(got['status'], 'success')
        self.assertEqual(got['missing_ids'], [999999])
        self.assertEqual(got['items'][0]['content'], '完整正文：先 umount 再换盘')

        searched = async_to_sync(search_memory)(tags=['minio'], tool_context=ctx)
        self.assertEqual(searched['status'], 'success')
        self.assertEqual(searched['mode'], 'filter')
        self.assertEqual([i['id'] for i in searched['items']], [doc_id])

        other_search = async_to_sync(search_memory)(
            platform='other-host', tool_context=_ctx(self.other.id)
        )
        self.assertEqual(other_search['total'], 0)

    def test_update_permissions_web_lock_and_version_rules(self):
        doc = MemoryDocument.objects.create(
            owner_user=self.owner,
            title='Redis 巡检',
            content='旧正文',
            content_hash='h',
            tags=['redis'],
            platform='cache-01',
            version=1,
            active_version=1,
            vectorization_status='ready',
            chunk_count=1,
        )
        denied = async_to_sync(update_memory)(
            id=doc.id, content='越权修改', tool_context=_ctx(self.other.id)
        )
        self.assertEqual(denied['status'], 'error')
        self.assertEqual(denied['code'], 'memory_permission_denied')

        ctx = _ctx(self.owner.id)
        self.fake_redis.set(
            f'memory:edit:doc:{doc.id}',
            '{"token": "web-token", "user_id": 1, "username": "admin"}',
            nx=True,
            ex=60,
        )
        locked = async_to_sync(update_memory)(
            id=doc.id, content='Agent 正文', tool_context=ctx
        )
        self.assertEqual(locked['status'], 'locked')
        self.assertEqual(locked['code'], 'memory_edit_lock_conflict')
        doc.refresh_from_db()
        self.assertEqual(doc.content, '旧正文')

        self.fake_redis.data.pop(f'memory:edit:doc:{doc.id}', None)
        updated = async_to_sync(update_memory)(
            id=doc.id, content='Agent 正文', tool_context=ctx
        )
        self.assertEqual(updated['status'], 'success')
        self.assertEqual(updated['item']['version'], 2)

    def test_inactive_or_missing_user_and_internal_error_return_safe_errors(self):
        missing_ctx_result = async_to_sync(get_memory)(ids=[1], tool_context=None)
        self.assertEqual(missing_ctx_result['code'], 'memory_unauthenticated')

        with patch(
            'apps.memory.tools.services.get_memory_documents',
            side_effect=RuntimeError('sensitive internal failure'),
        ):
            result = async_to_sync(get_memory)(ids=[1], tool_context=_ctx(self.owner.id))
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['code'], 'memory_internal_error')
        self.assertNotIn('sensitive', result['error_message'])

        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        inactive_result = async_to_sync(get_memory)(
            ids=[1], tool_context=_ctx(self.owner.id)
        )
        self.assertEqual(inactive_result['status'], 'error')
        self.assertEqual(inactive_result['code'], 'memory_unauthenticated')


class MemorySubAgentFactoryTests(SimpleTestCase):
    @patch('apps.memory.agent.subagent.Agent')
    def test_sub_agent_uses_given_model_and_four_tools(self, agent_class):
        model = SimpleNamespace(name='fake-model')
        result = create_memory_agent(model)

        self.assertIs(result, agent_class.return_value)
        kwargs = agent_class.call_args.kwargs
        self.assertEqual(kwargs['name'], 'memory_assistant')
        self.assertIs(kwargs['model'], model)
        self.assertEqual(
            [fn.__name__ for fn in kwargs['tools']],
            ['search_memory', 'get_memory', 'create_memory', 'update_memory'],
        )
        self.assertIn('整篇替换', kwargs['instruction'])
        self.assertIn('memory_assistant', kwargs['instruction'])
