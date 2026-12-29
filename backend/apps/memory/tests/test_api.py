from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.memory.models import MemoryChunk, MemoryDocument

from .fake_redis import FakeRedis

VECTOR = [0.01] * 2048


class MemoryApiTests(TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        patcher = patch(
            'apps.memory.services.edit_lock._get_redis_client',
            return_value=self.fake_redis,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        User = get_user_model()
        self.user = User.objects.create_user(username='alice', password='pw')
        self.other = User.objects.create_user(username='bob', password='pw')
        self.admin = User.objects.create_superuser(
            username='admin', password='pw'
        )
        self.client = APIClient()
        self.url = '/api/memories/'

    def acquire_lock(self, doc_id):
        response = self.client.post(
            f'{self.url}{doc_id}/edit-lock/',
            {},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']['lock_token']

    def create_memory(self, user=None, **overrides):
        user = user or self.user
        self.client.force_authenticate(user)
        payload = {
            'title': 'Postgres 慢查询排查',
            'content': '先执行 EXPLAIN ANALYZE 查看执行计划。',
            'tags': [' postgres ', '慢查询', 'postgres'],
            'platform': '',
        }
        payload.update(overrides)
        return self.client.post(self.url, payload, format='json')

    def test_requires_authentication(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.post(self.url, {}).status_code, 401)

    @patch('apps.memory.tasks.vectorize_memory_document.apply_async')
    def test_create_memory_manual_vectorization_only(self, mock_apply):
        response = self.create_memory(
            tags=['postgres', ' postgres ', '索引']
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['code'], 0)
        data = response.data['data']
        self.assertEqual(data['vectorization_status'], 'pending')
        self.assertEqual(data['version'], 1)
        self.assertEqual(data['active_version'], 0)
        self.assertEqual(data['tags'], ['postgres', '索引'])
        self.assertEqual(data['platform'], '')
        self.assertEqual(data['owner_user'], self.user.id)
        self.assertEqual(data['owner_username'], 'alice')
        self.assertEqual(data['scope'], 'shared')
        mock_apply.assert_not_called()

    def test_validation_errors_are_english(self):
        self.client.force_authenticate(self.user)
        for payload in (
            {'title': '   ', 'content': 'abc'},
            {'title': 't', 'content': '   '},
            {'title': 'x' * 201, 'content': 'abc'},
            {'title': 't', 'content': 'abc', 'tags': ['a' * 51]},
            {'title': 't', 'content': 'abc', 'tags': [f't{i}' for i in range(21)]},
        ):
            response = self.client.post(self.url, payload, format='json')
            self.assertEqual(response.status_code, 400, payload)

    def test_list_pagination_and_filters(self):
        self.create_memory(title='Redis 内存排查', content='查看 bigkey 分布', tags=['redis'], platform='node-1')
        self.create_memory(title='Postgres 慢查询', content='EXPLAIN 计划分析', tags=['postgres', 'db'], platform='node-2')
        self.create_memory(user=self.other, title='K8s 证书轮换', content='证书更新步骤', tags=['postgres'], platform='node-1')

        self.client.force_authenticate(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['total'], 3)
        self.assertEqual(len(response.data['data']['items']), 3)
        self.assertEqual(response.data['data']['page'], 1)

        by_tag = self.client.get(self.url, {'tag': 'postgres'}).data['data']
        self.assertEqual(by_tag['total'], 2)
        self.assertEqual(
            self.client.get(self.url, {'tag': 'post'}).data['data']['total'], 0
        )
        by_platform = self.client.get(self.url, {'platform': 'node-1'}).data['data']
        self.assertEqual(by_platform['total'], 2)
        by_keyword = self.client.get(self.url, {'keyword': 'EXPLAIN'}).data['data']
        self.assertEqual(by_keyword['total'], 1)
        mine = self.client.get(self.url, {'mine': 'true'}).data['data']
        self.assertEqual(mine['total'], 2)
        by_status = self.client.get(self.url, {'vectorization_status': 'pending'}).data['data']
        self.assertEqual(by_status['total'], 3)
        self.assertEqual(
            self.client.get(self.url, {'page_size': '0'}).status_code, 400
        )

    def test_update_permissions_and_versioning(self):
        doc_id = self.create_memory().data['data']['id']
        detail_url = f'{self.url}{doc_id}/'

        self.client.force_authenticate(self.other)
        self.assertEqual(
            self.client.patch(detail_url, {'title': 'hack'}, format='json').status_code,
            403,
        )
        self.assertEqual(self.client.delete(detail_url).status_code, 403)
        self.assertEqual(
            self.client.post(f'{detail_url}vectorize/').status_code, 403
        )

        self.client.force_authenticate(self.user)
        meta_only = self.client.patch(
            detail_url,
            {'title': '新标题', 'tags': ['new-tag'], 'platform': 'mac-local'},
            format='json',
        )
        self.assertEqual(meta_only.status_code, 400)

        meta_token = self.acquire_lock(doc_id)
        meta_only = self.client.patch(
            detail_url,
            {
                'title': '新标题',
                'tags': ['new-tag'],
                'platform': 'mac-local',
                'lock_token': meta_token,
            },
            format='json',
        )
        self.assertEqual(meta_only.status_code, 200)
        self.assertEqual(meta_only.data['data']['version'], 1)
        self.assertEqual(meta_only.data['data']['vectorization_status'], 'pending')

        content_token = self.acquire_lock(doc_id)
        content_change = self.client.patch(
            detail_url,
            {'content': '更新后的正文', 'lock_token': content_token},
            format='json',
        )
        self.assertEqual(content_change.status_code, 200)
        self.assertEqual(content_change.data['data']['version'], 2)
        self.assertEqual(content_change.data['data']['vectorization_status'], 'pending')

        self.client.force_authenticate(self.admin)
        admin_token = self.acquire_lock(doc_id)
        admin_update = self.client.patch(
            detail_url,
            {'title': 'admin edit', 'lock_token': admin_token},
            format='json',
        )
        self.assertEqual(admin_update.status_code, 200)
        self.assertEqual(admin_update.data['data']['title'], 'admin edit')

    @patch('apps.memory.tasks.vectorize_memory_document.apply_async')
    def test_manual_vectorize_dispatch_and_conflict(self, mock_apply):
        doc_id = self.create_memory().data['data']['id']
        vectorize_url = f'{self.url}{doc_id}/vectorize/'

        self.client.force_authenticate(self.user)
        response = self.client.post(vectorize_url)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            response.data['data']['vectorization_status'], 'processing'
        )
        mock_apply.assert_called_once()
        kwargs = mock_apply.call_args.kwargs
        self.assertEqual(kwargs['queue'], 'knowledge')
        self.assertEqual(
            kwargs['kwargs'], {'document_id': doc_id, 'target_version': 1}
        )

        conflict = self.client.post(vectorize_url)
        self.assertEqual(conflict.status_code, 409)
        self.assertIn('detail', conflict.data)

    @patch('apps.memory.tasks.vectorize_memory_document.apply_async')
    def test_dispatch_failure_marks_failed_with_english_message(self, mock_apply):
        mock_apply.side_effect = RuntimeError('broker down')
        doc_id = self.create_memory().data['data']['id']
        self.client.force_authenticate(self.user)
        response = self.client.post(f'{self.url}{doc_id}/vectorize/')
        self.assertEqual(response.status_code, 503)
        doc = MemoryDocument.objects.get(pk=doc_id)
        self.assertEqual(doc.vectorization_status, 'failed')
        self.assertEqual(
            doc.error_message,
            'Failed to dispatch the vectorization task. Please try again later.',
        )

    @patch('apps.memory.tasks.vectorize_memory_document.apply_async')
    def test_delete_cascades_chunks(self, mock_apply):
        doc = MemoryDocument.objects.get(
            pk=self.create_memory().data['data']['id']
        )
        from apps.system_setting.models import LLMModel, LLMProvider

        provider = LLMProvider.objects.create(
            name='emb', slug='emb', base_url='https://emb.example.com/v1'
        )
        model = LLMModel.objects.create(
            provider=provider,
            model_key='m',
            display_name='m',
            model_type='embedding',
            dimensions=2048,
        )
        MemoryChunk.objects.create(
            document=doc,
            version=1,
            chunk_index=0,
            content=doc.content,
            source_meta={'char_start': 0, 'char_end': 5},
            embedding=VECTOR,
            embedding_model=model,
            embedding_profile_hash='a' * 64,
        )
        self.client.force_authenticate(self.user)
        response = self.client.delete(f'{self.url}{doc.id}/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MemoryDocument.objects.filter(pk=doc.id).count(), 0)
        self.assertEqual(MemoryChunk.objects.filter(document_id=doc.id).count(), 0)
