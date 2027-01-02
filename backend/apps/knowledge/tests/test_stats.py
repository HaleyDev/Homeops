from django.test import TestCase

from apps.knowledge.models import KnowledgeBase, KnowledgeDocument, KnowledgeDocumentChunk
from apps.knowledge.services import get_knowledge_stats_summary
from apps.system_setting.models import EMBEDDING_DIMENSIONS, LLMModel, LLMProvider, ModelType


class KnowledgeStatsSummaryTests(TestCase):
    def test_empty_database_returns_zeroed_structure(self):
        result = get_knowledge_stats_summary()

        self.assertEqual(result['knowledge_base_count'], 0)
        self.assertEqual(result['document_count'], 0)
        self.assertEqual(result['chunk_count'], 0)
        self.assertEqual(
            set(result['status_counts']),
            set(KnowledgeDocument.Status.values),
        )
        self.assertTrue(all(value == 0 for value in result['status_counts'].values()))

    def test_aggregates_bases_documents_statuses_and_chunks(self):
        kb1 = KnowledgeBase.objects.create(name='运维手册', description='ops')
        kb2 = KnowledgeBase.objects.create(name='值班制度', description='oncall')
        for index, doc_status in enumerate(
            (
                KnowledgeDocument.Status.READY,
                KnowledgeDocument.Status.READY,
                KnowledgeDocument.Status.FAILED,
            ),
        ):
            KnowledgeDocument.objects.create(
                knowledge_base=kb1,
                original_name=f'doc-{index}.md',
                storage_key=f'kb1/doc-{index}.md',
                mime_type='text/markdown',
                extension='.md',
                size_bytes=100,
                content_hash=f'hash-{index}',
                status=doc_status,
            )
        provider = LLMProvider.objects.create(
            name='Embed Provider',
            slug='embed-provider',
            base_url='https://embed.example.com/v1',
        )
        model = LLMModel.objects.create(
            provider=provider,
            model_key='bge-m3',
            display_name='BGE M3',
            model_type=ModelType.EMBEDDING,
            dimensions=EMBEDDING_DIMENSIONS,
        )
        doc = KnowledgeDocument.objects.get(original_name='doc-0.md')
        for chunk_index in range(3):
            KnowledgeDocumentChunk.objects.create(
                document=doc,
                chunk_index=chunk_index,
                content=f'chunk {chunk_index}',
                embedding=[0.0] * EMBEDDING_DIMENSIONS,
                embedding_model=model,
                embedding_provider_id=provider.id,
                embedding_model_key='bge-m3',
                embedding_dimensions=EMBEDDING_DIMENSIONS,
                embedding_profile_hash='profile-hash',
                ingestion_version=1,
            )

        result = get_knowledge_stats_summary()

        self.assertEqual(result['knowledge_base_count'], 2)
        self.assertEqual(result['document_count'], 3)
        self.assertEqual(result['chunk_count'], 3)
        self.assertEqual(
            result['status_counts'],
            {
                'uploaded': 0,
                'processing': 0,
                'ready': 2,
                'failed': 1,
                'deleting': 0,
            },
        )
