from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.exceptions import APIException

from apps.memory.mcp import server as mcp_server
from apps.memory.models import MemoryChunk, MemoryDocument
from apps.memory.services import retrieval, writes
from apps.memory.services.exceptions import MemoryTaskDispatchFailed
from apps.system_setting.models import LLMModel, LLMProvider, ModelType
from utils.mcp.context import MCPRequestContext

from .fake_redis import FakeRedis

PROFILE_HASH = 'a' * 64


def _vec(primary, secondary=0.0):
    values = [0.0] * 2048
    values[0] = primary
    values[1] = secondary
    return values


class _FakeEmbedder:
    profile_hash = PROFILE_HASH
    vectors = [_vec(1.0)]

    def __init__(self, config):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def embed(self, texts):
        return [self.vectors[0] for _ in texts]


class MemoryMcpSearchTests(TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        patcher = patch(
            'apps.memory.services.edit_lock._get_redis_client',
            return_value=self.fake_redis,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        User = get_user_model()
        self.owner = User.objects.create_user(username='mem-owner', password='pw')
        provider = LLMProvider.objects.create(
            name='emb-test', slug='emb-test', base_url='https://emb.example.com/v1',
        )
        self.model = LLMModel.objects.create(
            provider=provider,
            model_key='emb-model',
            display_name='emb-model',
            model_type=ModelType.EMBEDDING,
            dimensions=2048,
        )

        def make_doc(title, content, tags, platform, chunks):
            doc = MemoryDocument.objects.create(
                owner_user=self.owner,
                title=title,
                content=content,
                content_hash='h' * 64,
                tags=tags,
                platform=platform,
                version=1,
                active_version=1,
                vectorization_status='ready',
                chunk_count=len(chunks),
            )
            for idx, vector in enumerate(chunks):
                MemoryChunk.objects.create(
                    document=doc,
                    version=1,
                    chunk_index=idx,
                    content=f'{title} chunk {idx}',
                    embedding=vector,
                    embedding_model_id=self.model.id,
                    embedding_profile_hash=PROFILE_HASH,
                )
            return doc

        # doc_a: 2 chunks strongly matching [1,0]; doc_b: 1 chunk medium; doc_c: orthogonal-ish.
        self.doc_a = make_doc(
            'Alpha Runbook',
            'Alpha FULL body',
            ['postgres'],
            'db-01',
            [_vec(1.0), _vec(0.95, 0.3)],
        )
        self.doc_b = make_doc(
            'Beta Runbook',
            'Beta FULL body',
            ['mysql'],
            'db-02',
            [_vec(0.85, 0.52)],
        )
        self.doc_c = make_doc(
            'Gamma Runbook',
            'Gamma FULL body',
            ['redis'],
            'cache-01',
            [_vec(0.6, 0.8)],
        )

        patcher = patch.object(retrieval, 'OpenAICompatibleEmbedder', _FakeEmbedder)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher_cfg = patch.object(
            retrieval,
            'get_effective_model_config',
            return_value=self.model,
        )
        patcher_cfg.start()
        self.addCleanup(patcher_cfg.stop)

    def test_vector_search_returns_whole_documents_deduped(self):
        _FakeEmbedder.vectors = [_vec(1.0)]
        result = retrieval.search_memory_documents(query='pg slow', top_k=10)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['mode'], 'vector')
        # 3 distinct documents, not 4 chunks; doc_a returned once with full body.
        self.assertEqual(result['total'], 3)
        self.assertEqual([i['id'] for i in result['items']], [self.doc_a.id, self.doc_b.id, self.doc_c.id])
        self.assertEqual(result['items'][0]['content'], 'Alpha FULL body')
        self.assertAlmostEqual(result['items'][0]['score'], 1.0, places=5)
        self.assertGreater(result['items'][0]['score'], result['items'][1]['score'])

    def test_vector_search_top_k_counts_documents_not_chunks(self):
        _FakeEmbedder.vectors = [_vec(1.0)]
        result = retrieval.search_memory_documents(query='pg', top_k=1)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['items'][0]['id'], self.doc_a.id)

    def test_vector_search_applies_tag_and_platform_filter_before_top_k(self):
        _FakeEmbedder.vectors = [_vec(1.0)]
        # Filter out top-ranked doc_a by tag -> lower-ranked matching doc must still appear.
        result = retrieval.search_memory_documents(
            query='pg',
            tags=['mysql', 'redis'],
            top_k=2,
        )
        self.assertEqual(
            [i['id'] for i in result['items']],
            [self.doc_b.id, self.doc_c.id],
        )
        # Tag OR + platform exact AND: only doc_c matches both.
        result = retrieval.search_memory_documents(
            query='pg',
            tags=['postgres', 'redis'],
            platform='cache-01',
            top_k=5,
        )
        self.assertEqual([i['id'] for i in result['items']], [self.doc_c.id])

    def test_filter_mode_fetches_by_tags_or_and_platform(self):
        result = retrieval.search_memory_documents(tags=['postgres', 'redis'])
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['mode'], 'filter')
        self.assertEqual({i['id'] for i in result['items']}, {self.doc_a.id, self.doc_c.id})
        self.assertIsNone(result['items'][0]['score'])
        self.assertEqual(result['items'][0]['content'], 'Alpha FULL body' if result['items'][0]['id'] == self.doc_a.id else 'Gamma FULL body')

        result = retrieval.search_memory_documents(platform='db-01')
        self.assertEqual([i['id'] for i in result['items']], [self.doc_a.id])

        result = retrieval.search_memory_documents(tags=['postgres'], platform='cache-01')
        self.assertEqual(result['total'], 0)

    def test_search_requires_query_or_filter_and_validates_params(self):
        for kwargs in ({}, {'query': '   '}, {'tags': []}, {'platform': ''}):
            result = retrieval.search_memory_documents(**kwargs)
            self.assertEqual(result['status'], 'error')
            self.assertEqual(result['code'], 'memory_invalid_parameter')
        self.assertEqual(retrieval.search_memory_documents(query='x', top_k=0)['status'], 'error')
        self.assertEqual(retrieval.search_memory_documents(query='x', top_k=999)['status'], 'error')
        self.assertEqual(retrieval.search_memory_documents(query='x', offset=-1)['status'], 'error')

    def test_get_memory_preserves_order_and_reports_missing(self):
        result = retrieval.get_memory_documents(ids=[self.doc_c.id, self.doc_a.id, self.doc_c.id, 999999])
        self.assertEqual(result['status'], 'success')
        self.assertEqual([i['id'] for i in result['items']], [self.doc_c.id, self.doc_a.id])
        self.assertEqual(result['missing_ids'], [999999])
        self.assertEqual(retrieval.get_memory_documents(ids=[])['status'], 'error')
        self.assertEqual(retrieval.get_memory_documents(ids=[0])['status'], 'error')


class MemoryMcpWriteTests(TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        patcher = patch(
            'apps.memory.services.edit_lock._get_redis_client',
            return_value=self.fake_redis,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        User = get_user_model()
        self.owner = User.objects.create_user(username='writer', password='pw')
        self.other = User.objects.create_user(username='other', password='pw')

    @patch.object(writes, 'request_memory_vectorization')
    def test_create_dispatches_vectorization_and_returns_owner_doc(self, mock_vec):
        def _mark_processing(doc_id):
            MemoryDocument.objects.filter(pk=doc_id).update(vectorization_status='processing')
        mock_vec.side_effect = _mark_processing

        result = writes.create_memory_for_agent(
            user=self.owner,
            title='  New Runbook  ',
            content='Body text',
            tags=[' ops ', 'ops'],
            platform=' host-1 ',
        )
        self.assertEqual(result['status'], 'success')
        item = result['item']
        self.assertEqual(item['title'], 'New Runbook')
        self.assertEqual(item['tags'], ['ops'])
        self.assertEqual(item['platform'], 'host-1')
        self.assertEqual(item['vectorization_status'], 'processing')
        self.assertEqual(mock_vec.call_count, 1)
        doc = MemoryDocument.objects.get(pk=item['id'])
        self.assertEqual(doc.owner_user_id, self.owner.id)

    @patch.object(writes, 'request_memory_vectorization')
    def test_create_dispatch_failure_still_returns_created_item(self, mock_vec):
        def _fail(doc_id):
            MemoryDocument.objects.filter(pk=doc_id).update(
                vectorization_status='failed',
                error_message='Failed to dispatch the vectorization task. Please try again later.',
            )
            raise MemoryTaskDispatchFailed()
        mock_vec.side_effect = _fail

        result = writes.create_memory_for_agent(
            user=self.owner, title='T', content='C', tags=['a'],
        )
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['item']['vectorization_status'], 'failed')
        self.assertIn('Failed to dispatch', result['item']['error_message'])
        self.assertEqual(MemoryDocument.objects.count(), 1)

    @patch.object(writes, 'request_memory_vectorization')
    def test_update_permissions_lock_and_processing_rules(self, mock_vec):
        doc = MemoryDocument.objects.create(
            owner_user=self.owner, title='T', content='C', content_hash='x',
            tags=['keep'], platform='p1', version=1, active_version=1,
            vectorization_status='ready', chunk_count=1,
        )
        denied = writes.update_memory_for_agent(
            user=self.other, document_id=doc.id, content='hack',
        )
        self.assertEqual(denied['status'], 'error')
        self.assertEqual(denied['code'], 'memory_permission_denied')

        # Simulate active web edit lock held by owner.
        self.fake_redis.set(
            f'memory:edit:doc:{doc.id}',
            '{"token": "web-token", "user_id": 1, "username": "writer"}',
            nx=True, ex=60,
        )
        locked = writes.update_memory_for_agent(
            user=self.owner, document_id=doc.id, content='agent edit',
        )
        self.assertEqual(locked['status'], 'locked')
        self.assertEqual(locked['code'], 'memory_edit_lock_conflict')
        mock_vec.assert_not_called()

        self.fake_redis.data.pop(f'memory:edit:doc:{doc.id}', None)
        MemoryDocument.objects.filter(pk=doc.id).update(vectorization_status='processing')
        busy = writes.update_memory_for_agent(user=self.owner, document_id=doc.id, content='agent edit')
        self.assertEqual(busy['status'], 'error')
        self.assertEqual(busy['code'], 'memory_vectorization_in_progress')

    @patch.object(writes, 'request_memory_vectorization')
    def test_update_version_rules_and_auto_vectorize(self, mock_vec):
        doc = MemoryDocument.objects.create(
            owner_user=self.owner, title='T', content='C', content_hash='x',
            tags=['keep', 'extra'], platform='p1', version=1, active_version=1,
            vectorization_status='ready', chunk_count=1,
        )
        # Metadata only change on ready doc: version unchanged, no vectorization.
        res = writes.update_memory_for_agent(
            user=self.owner, document_id=doc.id, tags=[], platform='',
        )
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['item']['tags'], [])
        self.assertEqual(res['item']['platform'], '')
        self.assertEqual(res['item']['version'], 1)
        mock_vec.assert_not_called()

        # Content change bumps version and auto-dispatches.
        res = writes.update_memory_for_agent(
            user=self.owner, document_id=doc.id, content='C2',
        )
        self.assertEqual(res['item']['version'], 2)
        self.assertEqual(mock_vec.call_count, 1)
        mock_vec.assert_called_with(doc.id)

        # Partial None keeps fields, and missing fields / invalid payloads rejected.
        res = writes.update_memory_for_agent(user=self.owner, document_id=doc.id)
        self.assertEqual(res['code'], 'memory_invalid_parameter')
        self.assertEqual(
            writes.update_memory_for_agent(user=self.owner, document_id=999999, content='x')['code'],
            'memory_not_found',
        )


class MemoryMcpThinShellTests(TestCase):
    def test_tools_use_context_user_and_reject_missing_context(self):
        with patch('apps.memory.mcp.server.get_current_mcp_context', return_value=None):
            self.assertEqual(mcp_server.search_memory(query='x')['code'], 'memory_unauthenticated')
            self.assertEqual(mcp_server.get_memory(ids=[1])['code'], 'memory_unauthenticated')
            self.assertEqual(mcp_server.create_memory(title='t', content='c')['code'], 'memory_unauthenticated')
            self.assertEqual(mcp_server.update_memory(id=1, content='c')['code'], 'memory_unauthenticated')

        fake_user = SimpleNamespace(id=7, is_active=True)
        ctx = MCPRequestContext(user=fake_user)
        with (
            patch('apps.memory.mcp.server.get_current_mcp_context', return_value=ctx),
            patch.object(mcp_server.services, 'create_memory_for_agent', return_value={'status': 'success'}) as mock_create,
        ):
            mcp_server.create_memory(title='t', content='c', tags=['a'], platform='p')
            mock_create.assert_called_once_with(
                user=fake_user, title='t', content='c', tags=['a'], platform='p',
            )

    def test_tool_specs_and_registered_domain(self):
        from utils.mcp import get_registered_domain

        descriptor = get_registered_domain('memory')
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.domain_key, 'memory')
        names = [spec.name for spec in descriptor.tools]
        self.assertEqual(names, ['search_memory', 'get_memory', 'create_memory', 'update_memory'])
        read_only_map = {s.name: s.read_only for s in descriptor.tools}
        self.assertEqual(read_only_map, {
            'search_memory': True,
            'get_memory': True,
            'create_memory': False,
            'update_memory': False,
        })
        self.assertIsNotNone(descriptor.app_factory)
