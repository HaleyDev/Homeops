from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient, APITestCase

from apps.skill_hub import storage as skill_storage
from apps.skill_hub.models import Skill, SkillVersion
from apps.skill_hub.services import SkillExportError
from utils.claude_code import ClaudeCodeTimeoutError

from ..models import CodeReviewRun, CodeReviewConfigEntry, CodeReviewWorkspace
from ..services import MAX_REVIEW_SKILLS
from ..tasks import _cleanup_run_workspace, _prepare_review_skills, execute_code_review


class SkillFactoryMixin:
    def _create_skill(self, name, version='v1', published=True, files=None, user=None):
        files = files or {
            'SKILL.md': (
                f'---\nname: {name}\ndescription: 规则说明\n---\n\n# {name}\n'
            ).encode('utf-8')
        }
        skill, _ = Skill.objects.get_or_create(
            name=name, defaults={'owner': user}
        )
        zip_bytes = skill_storage.build_zip(name, files)
        storage_key = skill_storage.save_zip(skill.uuid, version, zip_bytes)
        skill_version = SkillVersion.objects.create(
            skill=skill,
            version=version,
            description=f'{name} 规则说明',
            source_type=SkillVersion.SourceType.SKILL_MD,
            original_filename='SKILL.md',
            storage_key=storage_key,
            archive_name='SKILL.md.zip',
            size_bytes=len(zip_bytes),
            sha256=skill_storage.sha256_hex(zip_bytes),
            file_count=len(files),
            files=sorted(files),
            uploaded_by=user,
        )
        if published:
            skill.published_version = skill_version
            skill.save(update_fields=['published_version'])
        return skill, skill_version


class CodeReviewConfigEntryApiTests(SkillFactoryMixin, APITestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        override = override_settings(SKILL_HUB_ROOT=str(Path(self.tmp.name) / 'skills'))
        override.enable()
        self.addCleanup(override.disable)

        self.user = get_user_model().objects.create_user(
            username='cfg_owner', password='Pass12345!'
        )
        self.client.force_authenticate(self.user)
        self.url = '/api/ai-review/configs/'

    def test_requires_authentication(self):
        anon = APIClient()
        self.assertEqual(anon.get(self.url).status_code, 401)
        self.assertEqual(
            anon.post(self.url, {'skill_name': 'demo'}, format='json').status_code,
            401,
        )

    def test_requires_superuser(self):
        skill, _ = self._create_skill('normal-user-skill', user=self.user)
        entry = CodeReviewConfigEntry.objects.create(skill=skill)
        normal_client = APIClient()
        normal_client.force_authenticate(self.user)

        self.assertEqual(normal_client.get(self.url).status_code, 403)
        self.assertEqual(
            normal_client.post(
                self.url, {'skill_name': skill.name}, format='json'
            ).status_code,
            403,
        )
        self.assertEqual(
            normal_client.delete(f"{self.url}{entry.id}/").status_code, 403
        )
        self.assertEqual(
            normal_client.get('/api/ai-review/runs/').status_code, 200
        )
        self.assertEqual(CodeReviewConfigEntry.objects.count(), 1)

    def test_crud_and_validation_rules(self):
        admin = get_user_model().objects.create_superuser(
            username='cfg_admin', password='Pass12345!'
        )
        self.client.force_authenticate(admin)
        self._create_skill('django-style', user=self.user)
        Skill.objects.create(name='draft-only', owner=self.user)

        self.assertEqual(self.client.get(self.url).data['data'], [])

        created = self.client.post(
            self.url, {'skill_name': 'django-style'}, format='json'
        )
        self.assertEqual(created.status_code, 201, created.data)
        item = created.data['data']
        self.assertEqual(item['skill_name'], 'django-style')
        self.assertEqual(item['current_version'], 'v1')
        self.assertEqual(item['description'], 'django-style 规则说明')

        listed = self.client.get(self.url).data['data']
        self.assertEqual([row['skill_name'] for row in listed], ['django-style'])

        self.assertEqual(
            self.client.post(
                self.url, {'skill_name': 'django-style'}, format='json'
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                self.url, {'skill_name': 'unknown'}, format='json'
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                self.url, {'skill_name': 'draft-only'}, format='json'
            ).status_code,
            400,
        )

        deleted = self.client.delete(f"{self.url}{item['id']}/")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(CodeReviewConfigEntry.objects.exists())

    def test_enforces_max_count_limit(self):
        admin = get_user_model().objects.create_superuser(
            username='cfg_limit_admin', password='Pass12345!'
        )
        self.client.force_authenticate(admin)
        for index in range(MAX_REVIEW_SKILLS):
            self._create_skill(f'rule-{index}', user=self.user)
        CodeReviewConfigEntry.objects.bulk_create(
            CodeReviewConfigEntry(skill=Skill.objects.get(name=f'rule-{i}'))
            for i in range(MAX_REVIEW_SKILLS)
        )
        extra, _ = self._create_skill('extra-rule', user=self.user)
        response = self.client.post(
            self.url, {'skill_name': extra.name}, format='json'
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            CodeReviewConfigEntry.objects.count(), MAX_REVIEW_SKILLS
        )

    def test_skill_deletion_cascades_config_and_run_exposes_snapshot(self):
        skill, _ = self._create_skill('cascade-me', user=self.user)
        config = CodeReviewConfigEntry.objects.create(skill=skill)
        run = CodeReviewRun.objects.create(
            project_id=1,
            ref='main',
            sha='a' * 40,
            skills=[{'name': 'cascade-me', 'version': 'v1'}],
        )
        run_list = self.client.get('/api/ai-review/runs/').data['data']
        self.assertEqual(run_list[0]['skills'], [{'name': 'cascade-me', 'version': 'v1'}])

        create_res = self.client.post(
            '/api/ai-review/runs/',
            {'project_id': 1, 'ref': 'main', 'sha': 'b' * 40, 'skills': ['evil']},
            format='json',
        )
        self.assertEqual(create_res.status_code, 202)
        new_run = CodeReviewRun.objects.get(pk=create_res.data['data']['id'])
        self.assertEqual(new_run.skills, [])

        skill.delete()
        self.assertFalse(
            CodeReviewConfigEntry.objects.filter(pk=config.pk).exists()
        )

    def test_create_skills_field_ignored_cleanup_helper(self):
        run = CodeReviewRun.objects.create(
            project_id=1, ref='main', sha='a' * 40
        )
        outside = Path(self.tmp.name) / 'outside'
        outside.mkdir()
        (outside / 'marker.txt').write_text('keep')
        CodeReviewWorkspace.objects.create(run=run, path=str(outside))

        _cleanup_run_workspace(run.id, outside)
        self.assertTrue((outside / 'marker.txt').exists())
        ws = CodeReviewWorkspace.objects.get(run=run)
        self.assertEqual(ws.status, CodeReviewWorkspace.Status.CLEANUP_FAILED)





class ReviewSkillMaterializationTests(SkillFactoryMixin, TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        overrides = override_settings(
            SKILL_HUB_ROOT=str(root / 'skill-hub'),
            AI_REVIEW_WORKSPACE_ROOT=str(root / 'workspaces'),
            AI_REVIEW_GITLAB_BASE_URL='https://gitlab.example.com',
            AI_REVIEW_GITLAB_BOT_TOKEN='test-token',
        )
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.user = get_user_model().objects.create_user(
            username='exec_user', password='Pass12345!'
        )
        self.workspaces_root = root / 'workspaces'

    def _gitlab_mock(self, review_diff='diff --git a/a.py b/a.py\n'):
        client = mock.MagicMock()
        client.__enter__.return_value = client
        client.list_merge_requests.return_value = [{'iid': 7, 'sha': 'a' * 40}]
        client.get_merge_request.return_value = {
            'iid': 7,
            'state': 'opened',
            'source_branch': 'feature/demo',
            'sha': 'a' * 40,
            'diff_refs': {'base_sha': 'c' * 40, 'head_sha': 'a' * 40},
        }
        client.get_repository_diff.return_value = review_diff

        def checkout(project_id, target_dir, commit_sha):
            Path(target_dir).mkdir(parents=True, exist_ok=True)
            (Path(target_dir) / 'demo.py').write_text('print(1)\n')

        client.checkout_repository.side_effect = checkout
        return client

    def _create_run(self, sha='a' * 40):
        return CodeReviewRun.objects.create(
            project_id=42, ref='feature/demo', sha=sha
        )

    def test_prepare_copies_project_skill_files_and_snapshots_version(self):
        skill, v1 = self._create_skill(
            'security-review',
            files={
                'SKILL.md': b'# sec rules\n',
                'reference/checks.md': b'- check sql injection\n',
            },
            user=self.user,
        )
        CodeReviewConfigEntry.objects.create(skill=skill)

        ws = self.workspaces_root / 'manual' / 'ws'
        ws.mkdir(parents=True)
        run = self._create_run()

        names = _prepare_review_skills(run, ws)
        self.assertEqual(names, ['security-review'])
        self.assertEqual(
            (ws / '.claude' / 'skills' / 'security-review' / 'SKILL.md').read_bytes(),
            b'# sec rules\n',
        )
        self.assertEqual(
            (
                ws / '.claude' / 'skills' / 'security-review' / 'reference'
                / 'checks.md'
            ).read_text(),
            '- check sql injection\n',
        )
        run.refresh_from_db()
        self.assertEqual(run.skills, [{'name': 'security-review', 'version': 'v1'}])
        self.assertFalse((ws / 'output_schema.json').exists())

        _, v2 = self._create_skill(
            'security-review',
            version='v2',
            files={'SKILL.md': b'# sec rules v2\n'},
            user=self.user,
        )
        skill.refresh_from_db()
        # _create_skill 已把 published_version 切到 v2
        self.assertEqual(skill.published_version, v2)
        run2 = self._create_run(sha='b' * 40)
        _prepare_review_skills(run2, ws)
        self.assertEqual(
            (ws / '.claude' / 'skills' / 'security-review' / 'SKILL.md').read_bytes(),
            b'# sec rules v2\n',
        )
        run2.refresh_from_db()
        self.assertEqual(run2.skills[0]['version'], 'v2')

    def test_end_to_end_success_passes_skill_names_and_cleans_workspace(self):
        skill, _ = self._create_skill(
            'sec-check', files={'SKILL.md': b'# rules\n'}, user=self.user
        )
        CodeReviewConfigEntry.objects.create(skill=skill)
        run = self._create_run()

        seen = {}

        async def fake_execute(**kwargs):
            ws = Path(kwargs['workspace'])
            seen['skill_text'] = (
                ws / '.claude' / 'skills' / 'sec-check' / 'SKILL.md'
            ).read_text()
            seen['diff_exists'] = (ws / 'review_diff.patch').is_file()
            return SimpleNamespace(
                structured_output={
                    'summary': 'done',
                    'recommendation': 'ok',
                    'findings': [],
                }
            )

        executor = mock.Mock()
        executor.execute = mock.AsyncMock(side_effect=fake_execute)
        with (
            mock.patch(
                'apps.ai_review.tasks._build_gitlab_client',
                return_value=self._gitlab_mock(),
            ),
            mock.patch(
                'apps.ai_review.tasks._build_claude_executor',
                return_value=executor,
            ),
        ):
            execute_code_review(run.id)

        self.assertEqual(seen, {'skill_text': '# rules\n', 'diff_exists': True})
        executor.execute.assert_awaited_once()
        self.assertEqual(
            executor.execute.await_args.kwargs['skill_names'], ['sec-check']
        )
        run.refresh_from_db()
        self.assertEqual(run.status, CodeReviewRun.Status.SUCCEEDED)
        self.assertEqual(run.skills, [{'name': 'sec-check', 'version': 'v1'}])
        self.assertFalse((self.workspaces_root / str(run.id)).exists())
        ws_record = CodeReviewWorkspace.objects.get(run=run)
        self.assertEqual(ws_record.status, CodeReviewWorkspace.Status.CLEANED)
        self.assertIsNotNone(ws_record.cleaned_at)

    def test_export_failure_marks_run_failed_and_cleans_workspace(self):
        skill, _ = self._create_skill('broken', user=self.user)
        CodeReviewConfigEntry.objects.create(skill=skill)
        run = self._create_run()

        with (
            mock.patch(
                'apps.ai_review.tasks._build_gitlab_client',
                return_value=self._gitlab_mock(),
            ),
            mock.patch(
                'apps.ai_review.tasks.export_skill_files',
                side_effect=SkillExportError('missing zip'),
            ),
            mock.patch('apps.ai_review.tasks._build_claude_executor') as build_exec,
        ):
            execute_code_review(run.id)

        build_exec.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, CodeReviewRun.Status.FAILED)
        self.assertEqual(
            run.error_message,
            'Review Skill configuration or package is unavailable.',
        )
        self.assertFalse((self.workspaces_root / str(run.id)).exists())
        self.assertEqual(
            CodeReviewWorkspace.objects.get(run=run).status,
            CodeReviewWorkspace.Status.CLEANED,
        )

    def test_claude_failure_still_cleans_workspace(self):
        run = self._create_run()
        executor = mock.Mock()
        executor.execute = mock.AsyncMock(side_effect=ClaudeCodeTimeoutError())
        with (
            mock.patch(
                'apps.ai_review.tasks._build_gitlab_client',
                return_value=self._gitlab_mock(),
            ),
            mock.patch(
                'apps.ai_review.tasks._build_claude_executor',
                return_value=executor,
            ),
        ):
            execute_code_review(run.id)

        run.refresh_from_db()
        self.assertEqual(run.status, CodeReviewRun.Status.FAILED)
        self.assertFalse((self.workspaces_root / str(run.id)).exists())
        self.assertEqual(
            CodeReviewWorkspace.objects.get(run=run).status,
            CodeReviewWorkspace.Status.CLEANED,
        )
