from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from utils.claude_code import ClaudeCodeTimeoutError
from utils.gitlab import GitLabError

from .models import CodeReviewRun
from .tasks import execute_code_review


class CodeReviewExecutionTests(SimpleTestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        root = Path(self.temporary_directory.name)
        self.workspace_root = root / 'workspaces'
        self.skill_root = root / 'skills'
        skill_dir = self.skill_root / 'code-review'
        skill_dir.mkdir(parents=True)
        (skill_dir / 'SKILL.md').write_text('# Code Review\n', encoding='utf-8')
        (skill_dir / 'output_schema.json').write_text('{}\n', encoding='utf-8')

        self.settings_override = override_settings(
            AI_REVIEW_WORKSPACE_ROOT=str(self.workspace_root),
            AI_REVIEW_SKILL_ROOT=str(self.skill_root),
            AI_REVIEW_SKILL_NAME='code-review',
            AI_REVIEW_GITLAB_BASE_URL='https://gitlab.example.com',
            AI_REVIEW_GITLAB_BOT_TOKEN='test-token',
            AI_REVIEW_CLAUDE_MODEL='claude-test',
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
        executor.execute.assert_awaited_once_with(
            run_id=self.run.id,
            workspace=workspace,
            skill_name='code-review',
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
        self.assertTrue(
            (workspace / '.claude' / 'skills' / 'code-review' / 'SKILL.md').is_file()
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
        mark_failed.assert_called_once_with(self.run.id, 'Code checkout failed.')

    def test_claude_failure_marks_run_failed_with_stable_error_code(self):
        executor = mock.Mock()
        executor.execute = mock.AsyncMock(side_effect=ClaudeCodeTimeoutError())
        gitlab_client = mock.MagicMock()
        gitlab_client.__enter__.return_value = gitlab_client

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
