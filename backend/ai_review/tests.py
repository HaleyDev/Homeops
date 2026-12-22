from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from system_setting.models import LLMProvider, SelectionCategory
from utils.claude_code import ClaudeCodeTimeoutError
from utils.gitlab import GitLabClient, GitLabError

from .models import CodeReviewRun
from .tasks import _build_claude_executor, dispatch_code_review, execute_code_review


class CodeReviewDispatchTests(SimpleTestCase):
    @mock.patch('ai_review.tasks.CodeReviewRun.objects.filter')
    @mock.patch('ai_review.tasks.execute_code_review.apply_async')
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

    @mock.patch('ai_review.tasks.get_effective_model_config')
    @mock.patch('ai_review.tasks.ClaudeCodeExecutor')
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

    @mock.patch('ai_review.tasks.get_effective_model_config')
    @mock.patch('ai_review.tasks.ClaudeCodeExecutor')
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
        executor = mock.Mock()
        executor.execute = mock.AsyncMock(
            return_value=SimpleNamespace(structured_output=output)
        )
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        self.configure_gitlab_client(gitlab_client)

        with (
            mock.patch('ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('ai_review.tasks._build_claude_executor', return_value=executor),
            mock.patch('ai_review.tasks._mark_succeeded') as mark_succeeded,
            mock.patch('ai_review.tasks._mark_failed') as mark_failed,
            mock.patch(
                'ai_review.tasks.CodeReviewWorkspace.objects.create'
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
        self.assertEqual(
            (workspace / 'review_diff.patch').read_text(encoding='utf-8'),
            self.review_diff,
        )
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
        self.assertFalse((workspace / '.claude').exists())

    def test_empty_diff_marks_run_succeeded_without_calling_claude(self):
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        self.configure_gitlab_client(gitlab_client, review_diff='')

        with (
            mock.patch('ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('ai_review.tasks._build_claude_executor') as build_executor,
            mock.patch('ai_review.tasks._mark_succeeded') as mark_succeeded,
            mock.patch('ai_review.tasks.CodeReviewWorkspace.objects.create'),
        ):
            execute_code_review(self.run.id)

        build_executor.assert_not_called()
        mark_succeeded.assert_called_once_with(
            self.run.id,
            {
                'summary': 'No changes to review.',
                'suggestions': 'No changes are required.',
                'findings': [],
            },
        )

    def test_missing_merge_request_fails_before_checkout(self):
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client
        gitlab_client.list_merge_requests.return_value = []

        with (
            mock.patch('ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('ai_review.tasks._build_claude_executor') as build_executor,
            mock.patch('ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('ai_review.tasks.logger'),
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
            mock.patch('ai_review.tasks._claim_run', return_value=None),
            mock.patch('ai_review.tasks._create_workspace') as create_workspace,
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
            mock.patch('ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('ai_review.tasks._build_claude_executor') as build_executor,
            mock.patch('ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('ai_review.tasks.logger'),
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
            mock.patch('ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('ai_review.tasks._build_claude_executor', return_value=executor),
            mock.patch('ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('ai_review.tasks.logger'),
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
            mock.patch('ai_review.tasks._claim_run', return_value=self.run),
            mock.patch('ai_review.tasks._build_gitlab_client', return_value=gitlab_client),
            mock.patch('ai_review.tasks._build_claude_executor', return_value=executor),
            mock.patch('ai_review.tasks._mark_succeeded') as mark_succeeded,
            mock.patch('ai_review.tasks._mark_failed') as mark_failed,
            mock.patch('ai_review.tasks.CodeReviewWorkspace.objects.create'),
            mock.patch('ai_review.tasks.logger'),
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
