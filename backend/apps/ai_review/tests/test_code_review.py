from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.services import create_user_api_key
from apps.system_setting.models import LLMProvider, SelectionCategory
from utils.claude_code import ClaudeCodeTimeoutError
from utils.gitlab import GitLabClient, GitLabError

from ..models import CodeReviewRun, CodeReviewWorkspace
from ..services import write_back_review_comments
from ..tasks import _build_claude_executor, dispatch_code_review, execute_code_review


class CodeReviewDispatchTests(SimpleTestCase):
    @mock.patch('apps.ai_review.tasks.CodeReviewRun.objects.filter')
    @mock.patch('apps.ai_review.tasks.execute_code_review.apply_async')
    def test_dispatch_uses_default_celery_queue(self, apply_async, filter_runs):
        apply_async.return_value = SimpleNamespace(id='task-id')

        self.assertTrue(dispatch_code_review(3))

        apply_async.assert_called_once_with(kwargs={'run_id': 3})
        filter_runs.assert_called_once_with(pk=3)
        filter_runs.return_value.update.assert_called_once_with(
            celery_task_id='task-id'
        )


class CodeReviewExecutionTests(SimpleTestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        root = Path(self.temporary_directory.name)
        self.workspace_root = root / 'workspaces'

        self.settings_override = override_settings(
            AI_REVIEW_WORKSPACE_ROOT=str(self.workspace_root),
            AI_REVIEW_GITLAB_BASE_URL='https://gitlab.example.com',
            AI_REVIEW_GITLAB_BOT_TOKEN='test-token',
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        skills_patcher = mock.patch(
            'apps.ai_review.tasks._prepare_review_skills',
            return_value=[],
        )
        skills_patcher.start()
        self.addCleanup(skills_patcher.stop)
        filter_patcher = mock.patch(
            'apps.ai_review.tasks.CodeReviewWorkspace.objects.filter'
        )
        self.workspace_records_filter = filter_patcher.start()
        self.addCleanup(filter_patcher.stop)
        self.run = CodeReviewRun(
            id=1,
            project_id=42,
            ref='feature/demo',
            sha='a' * 40,
            checkout_sha='b' * 40,
            commit_message='Fix demo',
            commit_author='Alice',
            status=CodeReviewRun.Status.RUNNING,
        )
        self.base_sha = 'c' * 40
        self.review_diff = 'diff --git a/demo.py b/demo.py\n'

    def configure_gitlab_client(self, gitlab_client, review_diff=None):
        gitlab_client.list_merge_requests.return_value = [
            {'iid': 7, 'sha': self.run.sha}
        ]
        gitlab_client.get_merge_request.return_value = {
            'iid': 7,
            'state': 'opened',
            'source_branch': self.run.ref,
            'sha': self.run.sha,
            'diff_refs': {
                'base_sha': self.base_sha,
                'head_sha': self.run.sha,
            },
        }
        gitlab_client.get_repository_diff.return_value = (
            self.review_diff if review_diff is None else review_diff
        )

    @mock.patch('apps.ai_review.tasks.get_effective_model_config')
    @mock.patch('apps.ai_review.tasks.ClaudeCodeExecutor')
    def test_executor_uses_selected_openai_code_model_configuration(
        self, executor_class, get_config
    ):
        get_config.return_value = SimpleNamespace(
            api_key='test-secret',
            base_url='https://llm.example.com/v1',
            model_key='claude-test',
            protocol=LLMProvider.Protocol.OPENAI_COMPATIBLE,
        )

        _build_claude_executor()

        get_config.assert_called_once_with(SelectionCategory.CODE)
        executor_class.assert_called_once()
        kwargs = executor_class.call_args.kwargs
        self.assertEqual(kwargs['model'], 'claude-test')
        self.assertNotIn('max_turns', kwargs)
        self.assertEqual(
            kwargs['env'],
            {
                'ANTHROPIC_API_KEY': 'test-secret',
                'ANTHROPIC_BASE_URL': 'https://llm.example.com/v1',
            },
        )

    @mock.patch('apps.ai_review.tasks.get_effective_model_config')
    @mock.patch('apps.ai_review.tasks.ClaudeCodeExecutor')
    def test_executor_uses_anthropic_code_model_authentication(
        self, executor_class, get_config
    ):
        get_config.return_value = SimpleNamespace(
            api_key='test-secret',
            base_url='https://llm.example.com/api/plan',
            model_key='claude-test',
            protocol=LLMProvider.Protocol.ANTHROPIC_COMPATIBLE,
        )

        _build_claude_executor()

        get_config.assert_called_once_with(SelectionCategory.CODE)
        executor_class.assert_called_once()
        kwargs = executor_class.call_args.kwargs
        self.assertEqual(kwargs['model'], 'claude-test')
        self.assertEqual(
            kwargs['env'],
            {
                'ANTHROPIC_AUTH_TOKEN': 'test-secret',
                'ANTHROPIC_BASE_URL': 'https://llm.example.com/api/plan',
            },
        )

    def test_success_prepares_workspace_checks_out_sha_and_executes_claude(self):
        output = {
            'summary': 'Review complete.',
            'recommendation': 'Address the finding.',
            'findings': [{'file_path': 'demo.py', 'new_line': 8}],
        }
        captured = {}

        async def fake_execute(**kwargs):
            captured['diff'] = (
                Path(kwargs['workspace']) / 'review_diff.patch'
            ).read_text(encoding='utf-8')
            return SimpleNamespace(structured_output=output)

        executor = mock.Mock()
        executor.execute = mock.AsyncMock(side_effect=fake_execute)
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        self.configure_gitlab_client(gitlab_client)

        with (
            mock.patch('apps.ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('apps.ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('apps.ai_review.tasks._build_claude_executor', return_value=executor),
            mock.patch('apps.ai_review.tasks._mark_succeeded') as mark_succeeded,
            mock.patch('apps.ai_review.tasks._mark_failed') as mark_failed,
            mock.patch(
                'apps.ai_review.tasks.CodeReviewWorkspace.objects.create'
            ) as create_workspace,
        ):
            execute_code_review(self.run.id)

        workspace = self.workspace_root / str(self.run.id)
        create_workspace.assert_called_once_with(run=self.run, path=str(workspace))
        gitlab_client.checkout_repository.assert_called_once_with(
            project_id=42,
            target_dir=str(workspace / 'repo'),
            commit_sha='a' * 40,
        )
        gitlab_client.list_merge_requests.assert_called_once_with(
            project_id=42,
            source_branch='feature/demo',
        )
        gitlab_client.get_merge_request.assert_called_once_with(
            project_id=42,
            mr_iid=7,
        )
        gitlab_client.get_repository_diff.assert_called_once_with(
            repository_dir=str(workspace / 'repo'),
            base_sha=self.base_sha,
            head_sha=self.run.sha,
        )
        self.assertEqual(captured['diff'], self.review_diff)
        executor.execute.assert_awaited_once_with(
            run_id=self.run.id,
            workspace=workspace,
        )
        mark_succeeded.assert_called_once_with(
            self.run.id,
            {
                'summary': 'Review complete.',
                'suggestions': 'Address the finding.',
                'findings': [{'file_path': 'demo.py', 'new_line': 8}],
            },
        )
        mark_failed.assert_not_called()
        self.assertFalse(workspace.exists())
        self.assertEqual(
            self.workspace_records_filter.return_value.update.call_args.kwargs[
                'status'
            ],
            CodeReviewWorkspace.Status.CLEANED,
        )

    def test_empty_diff_marks_run_succeeded_without_calling_claude(self):
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        self.configure_gitlab_client(gitlab_client, review_diff='')

        with (
            mock.patch('apps.ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('apps.ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('apps.ai_review.tasks._build_claude_executor') as build_executor,
            mock.patch('apps.ai_review.tasks._mark_succeeded') as mark_succeeded,
            mock.patch('apps.ai_review.tasks.CodeReviewWorkspace.objects.create'),
        ):
            execute_code_review(self.run.id)

        build_executor.assert_not_called()
        empty_output = {
            'summary': 'No changes to review.',
            'suggestions': 'No changes are required.',
            'findings': [],
        }
        mark_succeeded.assert_called_once_with(self.run.id, empty_output)

    def test_missing_merge_request_fails_before_checkout(self):
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        gitlab_client.list_merge_requests.return_value = []

        with (
            mock.patch('apps.ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('apps.ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('apps.ai_review.tasks._build_claude_executor') as build_executor,
            mock.patch('apps.ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('apps.ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('apps.ai_review.tasks.logger'),
        ):
            execute_code_review(self.run.id)

        gitlab_client.checkout_repository.assert_not_called()
        build_executor.assert_not_called()
        mark_failed.assert_called_once_with(
            self.run.id,
            'Code repository preparation failed.',
        )

    def test_already_claimed_run_does_not_create_workspace(self):
        with (
            mock.patch('apps.ai_review.tasks._claim_run', return_value=None),
            mock.patch('apps.ai_review.tasks._create_workspace') as create_workspace,
        ):
            execute_code_review(self.run.id)

        create_workspace.assert_not_called()

    def test_checkout_failure_marks_run_failed_without_exposing_error_details(self):
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        self.configure_gitlab_client(gitlab_client)
        gitlab_client.checkout_repository.side_effect = GitLabError(
            'Sensitive Git command output'
        )

        with (
            mock.patch('apps.ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('apps.ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('apps.ai_review.tasks._build_claude_executor') as build_executor,
            mock.patch('apps.ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('apps.ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('apps.ai_review.tasks.logger'),
        ):
            execute_code_review(self.run.id)

        build_executor.assert_not_called()
        mark_failed.assert_called_once_with(
            self.run.id,
            'Code repository preparation failed.',
        )

    def test_claude_failure_marks_run_failed_with_stable_error_code(self):
        executor = mock.Mock()
        executor.execute = mock.AsyncMock(side_effect=ClaudeCodeTimeoutError())
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        self.configure_gitlab_client(gitlab_client)

        with (
            mock.patch('apps.ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('apps.ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('apps.ai_review.tasks._build_claude_executor', return_value=executor),
            mock.patch('apps.ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('apps.ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('apps.ai_review.tasks.logger'),
        ):
            execute_code_review(self.run.id)

        mark_failed.assert_called_once_with(
            self.run.id,
            'Claude Code execution failed (MODEL_TIMEOUT).',
        )

    def test_invalid_claude_output_marks_run_failed(self):
        executor = mock.Mock()
        executor.execute = mock.AsyncMock(
            return_value=SimpleNamespace(
                structured_output={'summary': 'Done', 'findings': 'invalid'}
            )
        )
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        self.configure_gitlab_client(gitlab_client)

        with (
            mock.patch('apps.ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('apps.ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('apps.ai_review.tasks._build_claude_executor', return_value=executor),
            mock.patch('apps.ai_review.tasks._mark_succeeded') as mark_succeeded,
            mock.patch('apps.ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('apps.ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('apps.ai_review.tasks.logger'),
        ):
            execute_code_review(self.run.id)

        mark_succeeded.assert_not_called()
        mark_failed.assert_called_once_with(
            self.run.id,
            'Review configuration or result validation failed.',
        )


class RepositoryDiffTests(SimpleTestCase):
    def test_generates_diff_between_exact_commits_without_external_diff_tools(self):
        client = GitLabClient(
            base_url='https://gitlab.example.com',
            token='test-token',
        )
        self.addCleanup(client.close)

        with mock.patch.object(
            client,
            '_run_git',
            return_value='diff content',
        ) as run_git:
            result = client.get_repository_diff(
                repository_dir='/tmp/review-repo',
                base_sha='c' * 40,
                head_sha='a' * 40,
            )

        self.assertEqual(result, 'diff content')
        run_git.assert_called_once_with(
            [
                'diff',
                '--no-color',
                '--no-ext-diff',
                '--no-textconv',
                '--find-renames',
                'c' * 40,
                'a' * 40,
            ],
            cwd=Path('/tmp/review-repo'),
        )


class CodeReviewCommentWriteBackTests(SimpleTestCase):
    """GitLab 评论回写服务测试（不访问数据库与真实 GitLab）。"""

    def setUp(self):
        self.run = SimpleNamespace(
            id=11,
            project_id=42,
            ref='feature/demo',
            sha='a' * 40,
            status=CodeReviewRun.Status.SUCCEEDED,
            summary='整体改动清晰，但存在一处空指针风险。',
            suggestions='建议先判空再取值。',
            findings=[
                {
                    'file_path': 'app/service.py',
                    'line_start': 10,
                    'line_end': 12,
                    'severity': 'high',
                    'message': 'user 可能为 None',
                    'suggestion': 'if user is None:\n    return',
                },
                {
                    'file_path': 'app/api.py',
                    'line_start': 5,
                    'severity': 'low',
                    'message': '缺少类型标注',
                },
            ],
        )

    def _mock_gitlab_client(
        self,
        merge_requests=None,
        notes=None,
        discussions=None,
        mr_sha='a' * 40,
        diff_refs=None,
    ):
        client = mock.MagicMock()
        client.__enter__.return_value = client
        client.list_merge_requests.return_value = (
            merge_requests
            if merge_requests is not None
            else [{'iid': 7, 'sha': mr_sha, 'state': 'opened'}]
        )
        client.get_merge_request.return_value = {
            'sha': mr_sha,
            'state': 'opened',
            'diff_refs': diff_refs,
        }
        client.list_merge_request_notes.return_value = notes or []
        client.list_merge_request_discussions.return_value = discussions or []
        client.create_merge_request_note.side_effect = lambda **kwargs: {
            'id': 9000 + client.create_merge_request_note.call_count,
        }
        client.update_merge_request_note.side_effect = lambda **kwargs: {'id': kwargs['note_id']}
        return client

    def test_creates_summary_and_finding_notes(self):
        client = self._mock_gitlab_client()
        with mock.patch('apps.ai_review.services.review_comments._build_gitlab_client', return_value=client):
            result = write_back_review_comments(self.run)

        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['mr_iid'], 7)
        self.assertEqual(result['posted_findings'], 2)
        self.assertEqual(client.create_merge_request_note.call_count, 3)
        client.update_merge_request_note.assert_not_called()

        summary_body = client.create_merge_request_note.call_args_list[0].kwargs['body']
        self.assertIn('<!-- homeops-ai-review:summary -->', summary_body)
        self.assertIn('整体改动清晰', summary_body)
        self.assertIn('建议先判空再取值', summary_body)

        finding_body = client.create_merge_request_note.call_args_list[1].kwargs['body']
        self.assertIn('**#1 [HIGH]** `app/service.py:10-12`', finding_body)
        self.assertIn('user 可能为 None', finding_body)
        self.assertIn('if user is None', finding_body)
        self.assertIn('<!-- homeops-ai-review:finding:', finding_body)

    def test_repeat_call_updates_summary_and_replaces_previous_findings(self):
        from apps.ai_review.services.review_comments import _finding_fingerprint

        first_body = (
            '<!-- homeops-ai-review:finding:'
            + _finding_fingerprint(self.run.findings[0])
            + ' -->\nbody'
        )
        notes = [
            {'id': 1001, 'body': '<!-- homeops-ai-review:summary -->\nold', 'system': False},
            {'id': 2001, 'body': first_body, 'system': False},
            {'id': 2002, 'body': 'system note', 'system': True},
            {'id': 2003, 'body': '人工评论：这里不能删', 'system': False},
        ]
        discussions = [
            {
                'id': 'disc-1',
                'notes': [
                    {'id': 3001, 'body': first_body, 'system': False},
                    {'id': 3002, 'body': '人工回复保留', 'system': False},
                ],
            },
            {
                'id': 'disc-2',
                'notes': [{'id': 3003, 'body': '人工行内讨论', 'system': False}],
            },
        ]
        client = self._mock_gitlab_client(notes=notes, discussions=discussions)
        with mock.patch('apps.ai_review.services.review_comments._build_gitlab_client', return_value=client):
            result = write_back_review_comments(self.run)

        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['posted_findings'], 2)
        self.assertEqual(result['deleted_findings'], 2)
        self.assertEqual(result['skipped_findings'], 0)

        # 总结原地更新且带上本次评审提交短 SHA
        client.update_merge_request_note.assert_called_once()
        self.assertEqual(client.update_merge_request_note.call_args.kwargs['note_id'], 1001)
        self.assertIn('aaaaaaaaaaaa', client.update_merge_request_note.call_args.kwargs['body'])

        # 旧普通问题评论删除，人工评论与系统评论不动
        deleted_note_ids = [
            call.kwargs['note_id']
            for call in client.delete_merge_request_note.call_args_list
        ]
        self.assertEqual(deleted_note_ids, [2001])

        # 旧行内问题评论删除，讨论里的人工回复与其他讨论不动
        discussion_deletes = [
            (call.kwargs['discussion_id'], call.kwargs['note_id'])
            for call in client.delete_merge_request_discussion_note.call_args_list
        ]
        self.assertEqual(discussion_deletes, [('disc-1', 3001)])

        # 本轮最新问题重新写入
        self.assertEqual(client.create_merge_request_note.call_count, 2)
        self.assertIn('app/service.py', client.create_merge_request_note.call_args_list[0].kwargs['body'])
        self.assertIn('app/api.py', client.create_merge_request_note.call_args_list[1].kwargs['body'])

    def test_skips_when_run_not_succeeded(self):
        self.run.status = CodeReviewRun.Status.RUNNING
        with mock.patch('apps.ai_review.services.review_comments._build_gitlab_client') as build_client:
            result = write_back_review_comments(self.run)
        self.assertEqual(result['status'], 'failed')
        build_client.assert_not_called()

    def test_fails_when_merge_request_missing_or_ambiguous(self):
        for mrs in ([], [
            {'iid': 7, 'sha': 'b' * 40, 'state': 'opened'},
            {'iid': 8, 'sha': 'c' * 40, 'state': 'opened'},
        ]):
            client = self._mock_gitlab_client(merge_requests=mrs)
            with mock.patch('apps.ai_review.services.review_comments._build_gitlab_client', return_value=client):
                result = write_back_review_comments(self.run)
            self.assertEqual(result['status'], 'failed')
            client.create_merge_request_note.assert_not_called()

    def test_branch_advanced_skips_stale_run_write_back(self):
        client = self._mock_gitlab_client(
            merge_requests=[{'iid': 9, 'sha': 'b' * 40, 'state': 'opened'}],
            mr_sha='b' * 40,
        )
        with mock.patch('apps.ai_review.services.review_comments._build_gitlab_client', return_value=client):
            result = write_back_review_comments(self.run)
        self.assertEqual(result['status'], 'success')
        self.assertTrue(result['skipped'])
        self.assertEqual(result['mr_iid'], 9)
        client.update_merge_request_note.assert_not_called()
        client.create_merge_request_note.assert_not_called()
        client.create_merge_request_discussion.assert_not_called()
        client.delete_merge_request_note.assert_not_called()
        client.delete_merge_request_discussion_note.assert_not_called()

    def test_inline_discussion_written_when_position_available(self):
        diff_refs = {
            'base_sha': 'b' * 40,
            'start_sha': 'b' * 40,
            'head_sha': 'a' * 40,
        }
        client = self._mock_gitlab_client(diff_refs=diff_refs)
        with mock.patch('apps.ai_review.services.review_comments._build_gitlab_client', return_value=client):
            result = write_back_review_comments(self.run)

        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['inline_findings'], 2)
        self.assertEqual(result['fallback_findings'], 0)
        self.assertEqual(client.create_merge_request_discussion.call_count, 2)
        position = client.create_merge_request_discussion.call_args.kwargs['position']
        self.assertEqual(position['head_sha'], 'a' * 40)
        self.assertEqual(position['new_line'], 5)
        # 行内 Discussion 成功时只需 1 条总结普通 Note
        self.assertEqual(client.create_merge_request_note.call_count, 1)

    def test_gitlab_error_returns_failed_without_raising_or_leaking_message(self):
        client = self._mock_gitlab_client()
        client.create_merge_request_note.side_effect = GitLabError('403 insufficient_granular_scope')
        with (
            mock.patch('apps.ai_review.services.review_comments._build_gitlab_client', return_value=client),
            self.assertLogs('apps.ai_review.services', level='WARNING') as captured,
        ):
            result = write_back_review_comments(self.run)

        self.assertEqual(result['status'], 'failed')
        joined = '\n'.join(captured.output)
        self.assertIn('GitLab review comment write-back failed', joined)
        self.assertNotIn('insufficient_granular_scope', joined)


class CodeReviewCommentEndpointTests(APITestCase):
    """CI 第三阶段独立回写评论接口测试（同步直调服务）。"""

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='ci_writer', password='Pass12345!'
        )
        _, raw_key = create_user_api_key(user=self.user, name='ci-comment-key')
        self.client.credentials(HTTP_AUTHORIZATION=f'Api-Key {raw_key}')
        self.run = CodeReviewRun.objects.create(
            project_id=42,
            ref='feature/demo',
            sha='a' * 40,
            status=CodeReviewRun.Status.SUCCEEDED,
            summary='ok',
        )
        self.url = f'/api/ai-review/runs/comment/?id={self.run.id}'

    def test_requires_authentication(self):
        response = APIClient().post(self.url)
        self.assertEqual(response.status_code, 401)

    def test_invalid_or_unknown_run_returns_failed_status(self):
        for url in (
            '/api/ai-review/runs/comment/',
            '/api/ai-review/runs/comment/?id=abc',
            '/api/ai-review/runs/comment/?id=0',
            '/api/ai-review/runs/comment/?id=999999',
        ):
            with self.subTest(url=url):
                with mock.patch(
                    'apps.ai_review.views.code_review.write_back_review_comments'
                ) as write_back:
                    response = self.client.post(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data['code'], 0)
                self.assertEqual(response.data['data']['status'], 'failed')
                write_back.assert_not_called()

    def test_calls_write_back_directly_and_returns_callback_status(self):
        for payload in (
            {'status': 'success', 'mr_iid': 7, 'posted_findings': 2, 'skipped_findings': 0},
            {'status': 'failed', 'reason': 'GitLab comment write-back failed.'},
        ):
            with self.subTest(payload=payload):
                with mock.patch(
                    'apps.ai_review.views.code_review.write_back_review_comments',
                    return_value=payload,
                ) as write_back:
                    response = self.client.post(self.url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data['data'], payload)
                write_back.assert_called_once_with(mock.ANY)
                self.assertEqual(write_back.call_args.args[0].id, self.run.id)


class CodeReviewRunAuthTests(APITestCase):
    """CodeReviewRunViewSet 鉴权测试：支持 API Key 与 JWT，拒绝匿名访问。"""

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='review_caller', password='Pass12345!'
        )
        _, self.raw_key = create_user_api_key(user=self.user, name='review-api-key')
        self.url = '/api/ai-review/runs/'

    def test_requires_authentication_and_accepts_api_key_and_jwt(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)

        invalid_client = APIClient()
        invalid_client.credentials(HTTP_AUTHORIZATION='Api-Key invalid.key')
        self.assertEqual(invalid_client.get(self.url).status_code, 401)

        api_key_client = APIClient()
        api_key_client.credentials(HTTP_AUTHORIZATION=f'Api-Key {self.raw_key}')
        self.assertEqual(api_key_client.get(self.url).status_code, 200)

        token = str(RefreshToken.for_user(self.user).access_token)
        jwt_client = APIClient()
        jwt_client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(jwt_client.get(self.url).status_code, 200)
