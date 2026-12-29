from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.knowledge.embeddings import EmbeddingError
from apps.memory.models import MemoryChunk, MemoryDocument
from apps.memory.services import (
    process_memory_document,
    request_memory_vectorization,
)
from apps.system_setting.models import LLMModel, LLMProvider, ModelType

VECTOR = [0.01] * 2048


class FakeEmbedder:
    def __init__(self, config):
        self.config = config
        self.profile_hash = 'b' * 64

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, tb):
        return None

    def embed(self, texts):
        return [VECTOR for _ in texts]


class FailingEmbedder(FakeEmbedder):
    def embed(self, texts):
        raise EmbeddingError('upstream secret detail should not leak')


class MemoryVectorizationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='owner', password='pw')
        provider = LLMProvider.objects.create(
            name='emb', slug='emb', base_url='https://emb.example.com/v1'
        )
        self.model = LLMModel.objects.create(
            provider=provider,
            model_key='m',
            display_name='m',
            model_type=ModelType.EMBEDDING,
            dimensions=2048,
        )
        self.doc = MemoryDocument.objects.create(
            title='分块测试',
            content='第一段内容。\n\n第二段内容，描述具体的排查步骤与注意事项。' * 40,
            content_hash='x' * 64,
            tags=['test'],
            owner_user=self.user,
            vectorization_status=MemoryDocument.VectorizationStatus.PENDING,
        )

    @patch('apps.memory.services.vectorization.get_effective_model_config')
    def test_process_vectorizes_and_activates_version(self, mock_config):
        mock_config.return_value = SimpleNamespace(model_id=self.model.id)
        with patch('apps.memory.tasks.dispatch_memory_vectorization', return_value=True):
            request_memory_vectorization(self.doc.id)

        ok_result = process_memory_document(
            self.doc.id, 1, embedder_factory=FakeEmbedder
        )
        self.assertTrue(ok_result)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.vectorization_status, 'ready')
        self.assertEqual(self.doc.active_version, 1)
        self.assertGreater(self.doc.chunk_count, 1)
        self.assertEqual(self.doc.chunk_count, MemoryChunk.objects.filter(document=self.doc).count())
        self.assertEqual(self.doc.error_message, '')

        duplicate = process_memory_document(
            self.doc.id, 1, embedder_factory=FakeEmbedder
        )
        self.assertFalse(duplicate)

    def test_embedding_failure_keeps_old_chunks_and_english_error(self):
        provider_model = self.model
        MemoryChunk.objects.create(
            document=self.doc,
            version=1,
            chunk_index=0,
            content='old chunk',
            source_meta={},
            embedding=VECTOR,
            embedding_model=provider_model,
            embedding_profile_hash='a' * 64,
        )
        self.doc.active_version = 1
        self.doc.chunk_count = 1
        self.doc.version = 2
        self.doc.vectorization_status = MemoryDocument.VectorizationStatus.PROCESSING
        self.doc.save(update_fields=(
            'active_version', 'chunk_count', 'version', 'vectorization_status'
        ))

        with patch(
            'apps.memory.services.vectorization.get_effective_model_config',
            return_value=SimpleNamespace(model_id=self.model.id),
        ):
            ok_result = process_memory_document(
                self.doc.id, 2, embedder_factory=FailingEmbedder
            )
        self.assertFalse(ok_result)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.vectorization_status, 'failed')
        self.assertEqual(self.doc.active_version, 1)
        self.assertEqual(self.doc.error_message, 'Embedding service request failed. Please retry vectorization.')
        self.assertTrue(MemoryChunk.objects.filter(document=self.doc).exists())

    def test_outdated_version_discarded_on_swap(self):
        class MutatingEmbedder(FakeEmbedder):
            def __init__(inner, config):
                super().__init__(config)

            def embed(inner, texts):
                MemoryDocument.objects.filter(pk=self.doc.id).update(version=2)
                return super().embed(texts)

        with patch('apps.memory.tasks.dispatch_memory_vectorization', return_value=True):
            request_memory_vectorization(self.doc.id)
        with patch(
            'apps.memory.services.vectorization.get_effective_model_config',
            return_value=SimpleNamespace(model_id=self.model.id),
        ):
            ok_result = process_memory_document(
                self.doc.id, 1, embedder_factory=MutatingEmbedder
            )
        self.assertFalse(ok_result)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.version, 2)
        self.assertEqual(self.doc.active_version, 0)
        self.assertEqual(MemoryChunk.objects.filter(document=self.doc).count(), 0)

    def test_celery_task_signature_executes_via_apply(self):
        from apps.memory.tasks import vectorize_memory_document

        with patch(
            'apps.memory.tasks.process_memory_document',
            return_value=True,
        ) as mocked_process:
            result = vectorize_memory_document.apply(
                kwargs={'document_id': self.doc.id, 'target_version': 1},
            ).get()
        self.assertTrue(result)
        mocked_process.assert_called_once_with(self.doc.id, 1)
