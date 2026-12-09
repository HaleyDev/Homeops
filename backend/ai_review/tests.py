from unittest import mock

from django.test import SimpleTestCase
from rest_framework.test import APIClient


class GitLabJobWebhookViewTests(SimpleTestCase):
    """最简接收端测试：不依赖数据库，只验证字段提取、日志和必填校验。"""

    def setUp(self):
        self.client = APIClient()
        self.url = '/api/ai-review/webhooks/gitlab/job/'

    @mock.patch('ai_review.views.logger')
    def test_post_logs_code_related_fields(self, logger):
        response = self.client.post(
            self.url,
            data={
                'project_id': 42,
                'ref': 'feature/demo',
                'sha': 'abc123',
                'checkout_sha': 'merged-result-sha',
                'commit': {'message': 'Fix demo', 'author_name': 'Alice'},
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['sha'], 'abc123')
        logger.info.assert_called_once_with(
            'gitlab_job_hook_received',
            project_id=42,
            ref='feature/demo',
            sha='abc123',
            checkout_sha='merged-result-sha',
            commit_message='Fix demo',
            commit_author='Alice',
        )

    def test_missing_required_fields_returns_400(self):
        response = self.client.post(
            self.url,
            data={'project_id': 42},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('ref', response.data)
        self.assertIn('sha', response.data)
