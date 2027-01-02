from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.memory.models import MemoryDocument
from apps.memory.services import get_memory_stats_summary


class MemoryStatsSummaryTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='memory-owner',
            password='password',
        )

    def create_doc(self, title, **kwargs):
        values = {
            'title': title,
            'content': f'{title} content',
            'content_hash': f'hash-{title}',
            'owner_user': self.user,
            'vectorization_status': MemoryDocument.VectorizationStatus.READY,
            'chunk_count': 2,
        }
        values.update(kwargs)
        return MemoryDocument.objects.create(**values)

    def test_empty_summary(self):
        result = get_memory_stats_summary()

        self.assertEqual(result['document_count'], 0)
        self.assertEqual(result['chunk_count'], 0)
        self.assertEqual(result['last_7d_updated_count'], 0)
        self.assertEqual(result['platform_counts'], [])

    def test_aggregates_only_active_docs_and_recent_updates(self):
        self.create_doc('recent-ready', chunk_count=4, platform='qoder')
        old_doc = self.create_doc(
            'old-failed',
            chunk_count=3,
            platform='qoder',
        )
        MemoryDocument.objects.filter(pk=old_doc.pk).update(
            updated_at=timezone.now() - timedelta(days=10),
        )
        self.create_doc('general', chunk_count=2, platform='')
        self.create_doc(
            'archived',
            status='deleted',
            chunk_count=99,
            platform='claude-code',
        )

        result = get_memory_stats_summary()

        self.assertEqual(result['document_count'], 3)
        self.assertEqual(result['chunk_count'], 9)
        self.assertEqual(result['last_7d_updated_count'], 2)
        self.assertEqual(
            result['platform_counts'],
            [
                {'platform': 'qoder', 'count': 2},
                {'platform': '', 'count': 1},
            ],
        )
