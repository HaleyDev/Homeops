from datetime import UTC, datetime
from unittest.mock import patch

from django.test import TestCase

from ..models import CodeReviewRun
from ..services import get_code_review_stats_summary


class CodeReviewStatsSummaryTests(TestCase):
    def setUp(self):
        self.now_patch = patch(
            'apps.ai_review.services.stats.timezone.now',
            return_value=datetime(2027, 1, 2, 4, 0, tzinfo=UTC),
        )
        self.now_patch.start()
        self.addCleanup(self.now_patch.stop)

    def create_run(self, status, created_at, project_id=1):
        run = CodeReviewRun.objects.create(
            project_id=project_id,
            ref='main',
            sha='a' * 40,
            status=status,
        )
        CodeReviewRun.objects.filter(pk=run.pk).update(created_at=created_at)
        return run

    def test_empty_statistics_returns_zero_filled_trend(self):
        result = get_code_review_stats_summary(days=7)

        self.assertEqual(result['days'], 7)
        self.assertEqual(result['total_count'], 0)
        self.assertEqual(result['last_7d_count'], 0)
        self.assertEqual(result['success_rate'], 0.0)
        self.assertEqual(
            result['status_counts'],
            {
                'PENDING': 0,
                'RUNNING': 0,
                'SUCCEEDED': 0,
                'FAILED': 0,
                'CANCELLED': 0,
            },
        )
        self.assertEqual(len(result['trend']), 7)
        self.assertEqual(result['trend'][0]['date'], '2026-12-27')
        self.assertEqual(result['trend'][-1]['date'], '2027-01-02')
        self.assertTrue(all(item['total'] == 0 for item in result['trend']))

    def test_status_counts_window_and_timezone_buckets(self):
        status = CodeReviewRun.Status
        # 2027-01-02 00:30 in Asia/Shanghai (still 2027-01-01 in UTC).
        self.create_run(status.SUCCEEDED, datetime(2027, 1, 1, 16, 30, tzinfo=UTC))
        self.create_run(status.FAILED, datetime(2026, 12, 31, 12, 0, tzinfo=UTC))
        self.create_run(status.PENDING, datetime(2026, 12, 20, 12, 0, tzinfo=UTC))
        self.create_run(status.SUCCEEDED, datetime(2026, 12, 1, 12, 0, tzinfo=UTC))

        result = get_code_review_stats_summary(days=14)

        self.assertEqual(result['total_count'], 4)
        self.assertEqual(result['last_7d_count'], 2)
        self.assertEqual(
            result['status_counts'],
            {
                'PENDING': 1,
                'RUNNING': 0,
                'SUCCEEDED': 2,
                'FAILED': 1,
                'CANCELLED': 0,
            },
        )
        self.assertEqual(result['success_rate'], 66.7)

        by_date = {item['date']: item for item in result['trend']}
        self.assertEqual(len(result['trend']), 14)
        self.assertEqual(
            by_date['2027-01-02'],
            {'date': '2027-01-02', 'total': 1, 'succeeded': 1, 'failed': 0},
        )
        self.assertEqual(
            by_date['2026-12-31'],
            {'date': '2026-12-31', 'total': 1, 'succeeded': 0, 'failed': 1},
        )
        self.assertEqual(
            by_date['2026-12-20'],
            {'date': '2026-12-20', 'total': 1, 'succeeded': 0, 'failed': 0},
        )

    def test_rejects_unsupported_days(self):
        with self.assertRaisesMessage(ValueError, 'days must be one of'):
            get_code_review_stats_summary(days=10)
