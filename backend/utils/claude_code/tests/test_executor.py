import asyncio
import json
from pathlib import Path
import tempfile
from unittest import mock

from claude_agent_sdk import (
    AssistantMessage,
    CLIConnectionError,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from django.test import SimpleTestCase

from ..errors import (
    ClaudeCodeExecutionError,
    ClaudeCodeTimeoutError,
    ConfigurationError,
    OutputSchemaError,
    SkillDefinitionError,
    WorkspaceError,
)
from ..executor import ClaudeCodeExecutor
from ..permissions import ReadOnlyPermissionPolicy
from .fakes import FakeClaudeCodeExecutor
from ..types import ReviewExecutionResult


SCHEMA = {
    'type': 'object',
    'properties': {
        'findings': {'type': 'array'},
    },
    'required': ['findings'],
    'additionalProperties': False,
}


def result_message(**overrides):
    values = {
        'subtype': 'success',
        'duration_ms': 120,
        'duration_api_ms': 100,
        'is_error': False,
        'num_turns': 2,
        'session_id': 'session-123',
        'total_cost_usd': 0.025,
        'usage': {'input_tokens': 100, 'output_tokens': 20},
        'structured_output': {'findings': []},
    }
    values.update(overrides)
    return ResultMessage(**values)


class ClaudeCodeExecutorTests(SimpleTestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.workspace, self.skill_dir = self.create_workspace('run-123')
        self.executor = ClaudeCodeExecutor(
            model='claude-test',
            env={'ANTHROPIC_API_KEY': 'test-secret'},
            timeout_seconds=5,
        )

    def create_workspace(self, run_id):
        workspace = Path(self.temporary_directory.name) / run_id
        skill_dir = workspace / '.claude' / 'skills' / 'functional_review'
        skill_dir.mkdir(parents=True)
        (workspace / 'repo').mkdir()
        (workspace / 'review_diff.patch').write_text('diff --git a/a.py b/a.py\n')
        (skill_dir / 'SKILL.md').write_text('# Functional review\n')
        (skill_dir / 'output_schema.json').write_text(json.dumps(SCHEMA))
        return workspace, skill_dir

    async def execute(self, **overrides):
        values = {
            'run_id': 'run-123',
            'workspace': self.workspace,
            'skill_name': 'functional_review',
        }
        values.update(overrides)
        return await self.executor.execute(**values)

    @mock.patch('utils.claude_code.executor.query')
    async def test_execute_maps_secure_options_and_collects_result(self, query_mock):
        captured = {}

        def fake_query(*, prompt, options):
            captured['prompt'] = prompt
            captured['options'] = options

            async def messages():
                yield AssistantMessage(
                    content=[ToolUseBlock(id='tool-1', name='Read', input={})],
                    model='claude-actual',
                )
                yield UserMessage(
                    content=[
                        ToolResultBlock(
                            tool_use_id='tool-1',
                            is_error=True,
                        )
                    ]
                )
                yield result_message()

            return messages()

        query_mock.side_effect = fake_query
        with mock.patch('utils.claude_code.executor.logger') as logger_mock:
            result = await self.execute()

        self.assertNotIn('test-secret', repr(logger_mock.mock_calls))
        options = captured['options']
        self.assertEqual(options.cwd, self.workspace.resolve())
        self.assertEqual(options.tools, ['Skill', 'Read', 'Grep', 'Glob'])
        self.assertEqual(options.allowed_tools, [])
        self.assertIn('Bash', options.disallowed_tools)
        self.assertIn('Write', options.disallowed_tools)
        self.assertEqual(options.setting_sources, ['project'])
        self.assertEqual(options.skills, ['functional_review'])
        self.assertEqual(options.mcp_servers, {})
        self.assertTrue(options.strict_mcp_config)
        self.assertEqual(options.permission_mode, 'default')
        self.assertIsNone(options.max_turns)
        self.assertEqual(options.output_format['schema'], SCHEMA)
        self.assertTrue(callable(options.can_use_tool))
        self.assertTrue(captured['prompt'].startswith('/functional_review\n'))

        self.assertEqual(result.structured_output, {'findings': []})
        self.assertEqual(result.session_id, 'session-123')
        self.assertEqual(result.model, 'claude-actual')
        self.assertEqual(result.cost_usd, 0.025)
        self.assertEqual(result.num_turns, 2)
        self.assertEqual(result.tool_summary[0].name, 'Read')
        self.assertEqual(result.tool_summary[0].calls, 1)
        self.assertEqual(result.tool_summary[0].errors, 1)

    @mock.patch('utils.claude_code.executor.query')
    async def test_execute_without_skill_uses_builtin_review_configuration(
        self, query_mock
    ):
        captured = {}

        def fake_query(*, prompt, options):
            captured['prompt'] = prompt
            captured['options'] = options

            async def messages():
                yield result_message(
                    structured_output={
                        'summary': 'Review complete.',
                        'recommendation': 'No changes required.',
                        'findings': [],
                    }
                )

            return messages()

        query_mock.side_effect = fake_query
        with mock.patch('utils.claude_code.executor.logger'):
            result = await self.executor.execute(
                run_id='run-123',
                workspace=self.workspace,
            )

        options = captured['options']
        self.assertEqual(options.skills, [])
        self.assertEqual(options.tools, ['Read', 'Grep', 'Glob'])
        self.assertEqual(
            options.output_format['schema']['required'],
            ['summary', 'recommendation', 'findings'],
        )
        self.assertTrue(
            captured['prompt'].startswith(
                'Review only the changes in review_diff.patch.'
            )
        )
        self.assertIn(
            'Do not report unrelated pre-existing issues.',
            captured['prompt'],
        )
        self.assertIn(
            'Never use absolute paths, parent traversal, container system paths, '
            'Python site-packages, SDK installation directories, or any path '
            'outside review_diff.patch and repo/.',
            captured['prompt'],
        )
        self.assertIn(
            'If required context is unavailable inside the workspace, continue without '
            'it and do not attempt another path outside the workspace.',
            captured['prompt'],
        )
        self.assertIn(
            'Write summary, recommendation, and each finding\'s message and suggestion in '
            'Simplified Chinese.',
            captured['prompt'],
        )
        self.assertNotIn('/functional_review', captured['prompt'])
        self.assertEqual(result.structured_output['summary'], 'Review complete.')

    @mock.patch('utils.claude_code.executor.query')
    async def test_execute_parses_json_result_when_structured_output_is_missing(self, query_mock):
        def fake_query(*, prompt, options):
            async def messages():
                yield result_message(
                    structured_output=None,
                    result=json.dumps({'findings': ['demo']}),
                )

            return messages()

        query_mock.side_effect = fake_query
        with mock.patch('utils.claude_code.executor.logger'):
            result = await self.execute()
        self.assertEqual(result.structured_output, {'findings': ['demo']})

    @mock.patch('utils.claude_code.executor.query')
    async def test_execute_rejects_output_that_violates_schema(self, query_mock):
        def fake_query(*, prompt, options):
            async def messages():
                yield result_message(structured_output={'findings': 'invalid'})

            return messages()

        query_mock.side_effect = fake_query
        with mock.patch('utils.claude_code.executor.logger'):
            with self.assertRaises(OutputSchemaError) as raised:
                await self.execute()
        self.assertEqual(raised.exception.code, 'OUTPUT_SCHEMA_ERROR')

    @mock.patch('utils.claude_code.executor.query')
    async def test_execute_maps_error_result_to_stable_code(self, query_mock):
        def fake_query(*, prompt, options):
            async def messages():
                yield result_message(
                    subtype='error_max_structured_output_retries',
                    is_error=True,
                    structured_output=None,
                )

            return messages()

        query_mock.side_effect = fake_query
        with mock.patch('utils.claude_code.executor.logger'):
            with self.assertRaises(ClaudeCodeExecutionError) as raised:
                await self.execute()
        self.assertEqual(raised.exception.code, 'OUTPUT_SCHEMA_ERROR')

    @mock.patch('utils.claude_code.executor.query')
    async def test_sdk_error_does_not_expose_sdk_message(self, query_mock):
        query_mock.side_effect = CLIConnectionError('sensitive SDK detail')
        with mock.patch('utils.claude_code.executor.logger'):
            with self.assertRaises(ClaudeCodeExecutionError) as raised:
                await self.execute()
        self.assertEqual(raised.exception.code, 'SDK_START_ERROR')
        self.assertNotIn('sensitive', str(raised.exception))

    @mock.patch('utils.claude_code.executor.query')
    async def test_execute_enforces_overall_timeout(self, query_mock):
        def fake_query(*, prompt, options):
            async def messages():
                await asyncio.sleep(5)
                yield result_message()

            return messages()

        query_mock.side_effect = fake_query
        executor = ClaudeCodeExecutor(
            model='claude-test',
            timeout_seconds=0.001,
        )
        with mock.patch('utils.claude_code.executor.logger'):
            with self.assertRaises(ClaudeCodeTimeoutError) as raised:
                await executor.execute(
                    run_id='run-123',
                    workspace=self.workspace,
                    skill_name='functional_review',
                )
        self.assertEqual(raised.exception.code, 'MODEL_TIMEOUT')

    async def test_invalid_workspace_and_skill_are_rejected_before_sdk_call(self):
        with mock.patch('utils.claude_code.executor.logger'):
            with self.assertRaises(WorkspaceError):
                await self.execute(workspace='relative/workspace')
            with self.assertRaises(SkillDefinitionError):
                await self.execute(skill_name='../other-skill')

    async def test_missing_or_invalid_schema_is_rejected(self):
        schema_path = self.skill_dir / 'output_schema.json'
        schema_path.write_text('[]')
        with mock.patch('utils.claude_code.executor.logger'):
            with self.assertRaises(OutputSchemaError):
                await self.execute()

    @mock.patch('utils.claude_code.executor.query')
    async def test_same_executor_runs_multiple_workspaces_concurrently(self, query_mock):
        other_workspace, _ = self.create_workspace('run-456')
        options_by_run = {}
        active_queries = 0
        max_active_queries = 0

        def fake_query(*, prompt, options):
            run_id = options.cwd.name
            options_by_run[run_id] = options

            async def messages():
                nonlocal active_queries, max_active_queries
                active_queries += 1
                max_active_queries = max(max_active_queries, active_queries)
                try:
                    await asyncio.sleep(0.01)
                    yield AssistantMessage(
                        content=[
                            ToolUseBlock(id=f'{run_id}-tool', name='Read', input={})
                        ],
                        model=f'model-{run_id}',
                    )
                    yield result_message(
                        session_id=f'session-{run_id}',
                        structured_output={'findings': [run_id]},
                    )
                finally:
                    active_queries -= 1

            return messages()

        query_mock.side_effect = fake_query
        with mock.patch('utils.claude_code.executor.logger'):
            first, second = await asyncio.gather(
                self.execute(),
                self.execute(run_id='run-456', workspace=other_workspace),
            )

        self.assertEqual(max_active_queries, 2)
        self.assertEqual(first.session_id, 'session-run-123')
        self.assertEqual(first.structured_output, {'findings': ['run-123']})
        self.assertEqual(first.model, 'model-run-123')
        self.assertEqual(first.tool_summary[0].calls, 1)
        self.assertEqual(second.session_id, 'session-run-456')
        self.assertEqual(second.structured_output, {'findings': ['run-456']})
        self.assertEqual(second.model, 'model-run-456')
        self.assertEqual(second.tool_summary[0].calls, 1)
        self.assertEqual(options_by_run['run-123'].cwd, self.workspace.resolve())
        self.assertEqual(options_by_run['run-456'].cwd, other_workspace.resolve())
        self.assertIsNot(options_by_run['run-123'].env, options_by_run['run-456'].env)

    @mock.patch('utils.claude_code.executor.query')
    async def test_one_timeout_does_not_cancel_a_concurrent_run(self, query_mock):
        other_workspace, _ = self.create_workspace('run-456')

        def fake_query(*, prompt, options):
            async def messages():
                if options.cwd.name == 'run-123':
                    await asyncio.sleep(5)
                yield result_message(session_id=f'session-{options.cwd.name}')

            return messages()

        query_mock.side_effect = fake_query
        executor = ClaudeCodeExecutor(model='claude-test', timeout_seconds=0.01)
        with mock.patch('utils.claude_code.executor.logger'):
            timed_out, completed = await asyncio.gather(
                executor.execute(
                    run_id='run-123',
                    workspace=self.workspace,
                    skill_name='functional_review',
                ),
                executor.execute(
                    run_id='run-456',
                    workspace=other_workspace,
                    skill_name='functional_review',
                ),
                return_exceptions=True,
            )

        self.assertIsInstance(timed_out, ClaudeCodeTimeoutError)
        self.assertEqual(completed.session_id, 'session-run-456')

    def test_invalid_executor_configuration_is_rejected(self):
        with self.assertRaises(ConfigurationError):
            ClaudeCodeExecutor(model='')


class ReadOnlyPermissionPolicyTests(SimpleTestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.workspace = Path(self.temporary_directory.name) / 'workspace'
        self.workspace.mkdir()
        self.policy = ReadOnlyPermissionPolicy(
            run_id='run-123',
            workspace=self.workspace,
            skill_name='functional_review',
        )
        logger_patcher = mock.patch('utils.claude_code.permissions.logger')
        logger_patcher.start()
        self.addCleanup(logger_patcher.stop)

    def check(self, tool_name, input_data):
        return asyncio.run(self.policy.can_use_tool(tool_name, input_data, None))

    def test_allows_selected_skill_and_relative_workspace_reads(self):
        self.assertIsInstance(
            self.check('Skill', {'skill': 'functional_review'}),
            PermissionResultAllow,
        )
        self.assertIsInstance(
            self.check('Read', {'file_path': 'repo/example.py'}),
            PermissionResultAllow,
        )
        self.assertIsInstance(
            self.check('Glob', {'path': 'repo', 'pattern': '**/*.py'}),
            PermissionResultAllow,
        )
        self.assertIsInstance(
            self.check('Grep', {'path': 'repo', 'glob': '*.py'}),
            PermissionResultAllow,
        )

    def test_denies_other_tools_and_skills(self):
        self.assertIsInstance(self.check('Bash', {'command': 'pwd'}), PermissionResultDeny)
        self.assertIsInstance(
            self.check('Skill', {'skill': 'other_skill'}),
            PermissionResultDeny,
        )

    def test_denies_skill_when_review_has_no_assigned_skill(self):
        policy = ReadOnlyPermissionPolicy(
            run_id='run-123',
            workspace=self.workspace,
        )
        result = asyncio.run(
            policy.can_use_tool('Skill', {'skill': None}, None)
        )
        self.assertIsInstance(result, PermissionResultDeny)

    def test_denies_absolute_paths_and_parent_traversal(self):
        for path in ('/etc/passwd', '../outside.txt', 'repo/../../outside.txt'):
            with self.subTest(path=path):
                self.assertIsInstance(
                    self.check('Read', {'file_path': path}),
                    PermissionResultDeny,
                )
        self.assertIsInstance(
            self.check('Glob', {'pattern': '../outside/*.py'}),
            PermissionResultDeny,
        )
        self.assertIsInstance(
            self.check('Grep', {'path': '/tmp', 'glob': '*.py'}),
            PermissionResultDeny,
        )

    def test_denies_symlink_that_resolves_outside_workspace(self):
        outside_file = Path(self.temporary_directory.name) / 'outside.txt'
        outside_file.write_text('secret')
        link = self.workspace / 'linked-secret.txt'
        link.symlink_to(outside_file)
        self.assertIsInstance(
            self.check('Read', {'file_path': link.name}),
            PermissionResultDeny,
        )


class FakeClaudeCodeExecutorTests(SimpleTestCase):
    async def test_fake_returns_results_and_records_narrow_calls(self):
        expected = ReviewExecutionResult(
            structured_output={'findings': []},
            session_id='fake-session',
            model='fake-model',
        )
        executor = FakeClaudeCodeExecutor(expected)
        result = await executor.execute(
            run_id=123,
            workspace='/tmp/run-123',
            skill_name='functional_review',
        )
        self.assertIs(result, expected)
        self.assertEqual(executor.calls[0].run_id, '123')
        self.assertEqual(executor.calls[0].skill_name, 'functional_review')

    async def test_fake_can_raise_configured_error(self):
        executor = FakeClaudeCodeExecutor(OutputSchemaError())
        with self.assertRaises(OutputSchemaError):
            await executor.execute(
                run_id='run-123',
                workspace='/tmp/run-123',
                skill_name='functional_review',
            )



class MultiSkillReferenceExecutorTests(SimpleTestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.workspace = Path(self.temporary_directory.name) / 'ws'
        self.workspace.mkdir()
        (self.workspace / 'repo').mkdir()
        (self.workspace / 'review_diff.patch').write_text('diff')
        for name in ('alpha', 'beta'):
            skill_dir = self.workspace / '.claude' / 'skills' / name
            skill_dir.mkdir(parents=True)
            (skill_dir / 'SKILL.md').write_text(f'# {name} rules')
        self.executor = ClaudeCodeExecutor(model='claude-test')

    @mock.patch('utils.claude_code.executor.query')
    async def test_multi_skill_mode_loads_project_skills_with_common_schema(self, query_mock):
        captured = {}

        def fake_query(*, prompt, options):
            captured['prompt'] = prompt
            captured['options'] = options

            async def messages():
                yield result_message(
                    structured_output={
                        'summary': 'ok',
                        'recommendation': 'none',
                        'findings': [],
                    }
                )

            return messages()

        query_mock.side_effect = fake_query
        await self.executor.execute(
            run_id='run-x',
            workspace=self.workspace,
            skill_names=['beta', 'alpha', 'beta'],
        )

        options = captured['options']
        self.assertEqual(options.skills, ['alpha', 'beta'])
        self.assertEqual(options.tools, ['Skill', 'Read', 'Grep', 'Glob'])
        self.assertEqual(options.setting_sources, ['project'])
        self.assertEqual(
            options.output_format['schema']['required'],
            ['summary', 'recommendation', 'findings'],
        )
        self.assertNotIn('load Skills,', options.system_prompt['append'])
        self.assertIn('alpha, beta', captured['prompt'])
        self.assertIn('review_diff.patch', captured['prompt'])

    async def test_rejects_both_single_and_multi_skill_arguments(self):
        with self.assertRaises(ConfigurationError):
            await self.executor.execute(
                run_id='run-x',
                workspace=self.workspace,
                skill_name='alpha',
                skill_names=['beta'],
            )

    def test_permission_policy_allows_only_listed_skills(self):
        policy = ReadOnlyPermissionPolicy(
            run_id='run-x',
            workspace=self.workspace,
            skill_names=['alpha', 'beta'],
        )
        self.assertIsInstance(
            asyncio.run(policy.can_use_tool('Skill', {'skill': 'beta'}, None)),
            PermissionResultAllow,
        )
        self.assertIsInstance(
            asyncio.run(policy.can_use_tool('Skill', {'skill': 'gamma'}, None)),
            PermissionResultDeny,
        )
