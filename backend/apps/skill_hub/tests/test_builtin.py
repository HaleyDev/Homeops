import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.skill_hub import builtin
from apps.skill_hub.models import Skill, SkillVersion

BUILTIN_MD = (
    '---\n'
    'name: builtin-guide\n'
    'description: 内置使用指南\n'
    '---\n\n'
    '# 内置指南\n\n第一步操作。\n'
).encode()


class BuiltinSkillTests(TestCase):
    def setUp(self):
        self.storage_dir = tempfile.TemporaryDirectory()
        self.builtin_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.storage_dir.cleanup)
        self.addCleanup(self.builtin_dir.cleanup)
        overrides = override_settings(
            SKILL_HUB_ROOT=self.storage_dir.name,
            SKILL_HUB_BUILTIN_DIR=self.builtin_dir.name,
        )
        overrides.enable()
        self.addCleanup(overrides.disable)

        self.entry_path = Path(self.builtin_dir.name) / 'builtin-guide.md'
        self.entry_path.write_bytes(BUILTIN_MD)

        registry_patch = patch.dict(
            builtin.BUILTIN_SKILLS,
            {
                'builtin-guide': {
                    'filename': 'builtin-guide.md',
                    'version': '2.1.0',
                    'tags': ['builtin', 'mcp', 'memory'],
                }
            },
            clear=True,
        )
        registry_patch.start()
        self.addCleanup(registry_patch.stop)

        self.user = get_user_model().objects.create_user(
            username='owner', password='password'
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.public_client = APIClient()
        self.list_url = '/api/skill-hub/skills/'

    def test_shipped_builtin_md_files_are_valid_and_registered(self):
        # 校验仓库内真实提交的内置文件与默认注册表，不受临时目录与 mock 影响
        with override_settings(SKILL_HUB_BUILTIN_DIR=None), patch.dict(
            builtin.BUILTIN_SKILLS,
            {
                'shared-memory': {
                    'filename': 'shared-memory.md',
                    'version': '1.0.0',
                    'tags': ['builtin', 'mcp', 'memory'],
                },
                'knowledge-base': {
                    'filename': 'knowledge-base.md',
                    'version': '1.0.0',
                    'tags': ['builtin', 'mcp', 'knowledge'],
                },
            },
            clear=True,
        ):
            for name, tool_markers in (
                ('shared-memory', (b'search_memory', b'update_memory')),
                ('knowledge-base', (b'list_knowledge_bases', b'knowledge_search')),
            ):
                item = builtin.get_builtin_skill(name)
                self.assertIsNotNone(item, name)
                self.assertEqual(item['name'], name)
                self.assertTrue(item['description'])
                for marker in tool_markers:
                    self.assertIn(marker, item['content'])

            response = self.client.get(self.list_url, {'kind': 'builtin'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                [entry['name'] for entry in response.data['data']['items']],
                ['knowledge-base', 'shared-memory'],
            )

    def test_list_merges_builtin_without_db_records(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        self.assertEqual(data['total'], 1)
        item = data['items'][0]
        self.assertEqual(item['name'], 'builtin-guide')
        self.assertEqual(item['kind'], 'builtin')
        self.assertEqual(item['current_version'], '2.1.0')
        self.assertFalse(item['can_manage'])
        self.assertEqual(item['status'], 'ready')
        self.assertEqual(item['source_type'], 'skill_md')
        self.assertEqual(item['id'], 'builtin-builtin-guide')
        self.assertFalse(Skill.objects.exists())
        self.assertFalse(SkillVersion.objects.exists())

    def test_list_kind_keyword_tag_filters(self):
        upload = SimpleUploadedFile(
            'SKILL.md',
            b'---\nname: custom-guide\ndescription: \xe8\x87\xaa\xe5\xae\x9a\xe4\xb9\x89\xe6\x8c\x87\xe5\x8d\x97\n---\n\nbody\n',
        )
        created = self.client.post(
            self.list_url,
            {'file': upload, 'version': 'v1', 'tags': '["custom"]'},
            format='multipart',
        )
        self.assertEqual(created.status_code, 201, created.data)

        all_items = self.client.get(self.list_url).data['data']
        self.assertEqual(all_items['total'], 2)
        self.assertEqual(all_items['items'][0]['kind'], 'builtin')

        builtin_only = self.client.get(self.list_url, {'kind': 'builtin'}).data['data']
        self.assertEqual(builtin_only['total'], 1)
        self.assertEqual(builtin_only['items'][0]['name'], 'builtin-guide')

        custom_only = self.client.get(self.list_url, {'kind': 'custom'}).data['data']
        self.assertEqual(custom_only['total'], 1)
        self.assertEqual(custom_only['items'][0]['kind'], 'custom')

        keyword_hit = self.client.get(
            self.list_url, {'keyword': '内置'}
        ).data['data']
        self.assertEqual(keyword_hit['total'], 1)
        self.assertEqual(keyword_hit['items'][0]['name'], 'builtin-guide')

        tag_hit = self.client.get(
            self.list_url, {'tag': 'memory'}
        ).data['data']
        self.assertEqual(tag_hit['total'], 1)
        self.assertEqual(tag_hit['items'][0]['name'], 'builtin-guide')

        tag_miss = self.client.get(
            self.list_url, {'kind': 'builtin', 'tag': 'custom'}
        ).data['data']
        self.assertEqual(tag_miss['total'], 0)

        bad_kind = self.client.get(self.list_url, {'kind': 'other'})
        self.assertEqual(bad_kind.status_code, 400)

        tags_summary = self.client.get('/api/skill-hub/skills/tags/').data['data']['items']
        summary = {entry['name']: entry['count'] for entry in tags_summary}
        self.assertEqual(summary.get('memory'), 1)
        self.assertEqual(summary.get('custom'), 1)

    def test_builtin_download_returns_raw_markdown(self):
        response = self.public_client.get(
            '/api/skill-hub/skills/builtin-guide/download/'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, BUILTIN_MD)
        self.assertIn('builtin-guide.md', response['Content-Disposition'])
        self.assertEqual(
            response['Content-Type'], 'text/markdown; charset=utf-8'
        )

        mismatch = self.client.get(
            '/api/skill-hub/skills/builtin-guide/versions/9.9.9/download/'
        )
        self.assertEqual(mismatch.status_code, 404)

    def test_builtin_discovery_and_preview_source(self):
        index = self.public_client.get('/.well-known/skills/index.json').json()
        entry = next(
            (s for s in index['skills'] if s['name'] == 'builtin-guide'), None
        )
        self.assertIsNotNone(entry)
        self.assertEqual(entry['files'], ['SKILL.md'])

        doc = self.public_client.get(
            '/.well-known/skills/builtin-guide/SKILL.md'
        )
        self.assertEqual(doc.status_code, 200)
        self.assertEqual(doc.content, BUILTIN_MD)

        other_file = self.public_client.get(
            '/.well-known/skills/builtin-guide/scripts/run.sh'
        )
        self.assertEqual(other_file.status_code, 404)

        versions = self.client.get(
            '/api/skill-hub/skills/builtin-guide/versions/'
        ).data['data']['items']
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]['version'], '2.1.0')
        self.assertTrue(versions[0]['is_current'])

    def test_upload_same_name_and_write_endpoints_blocked(self):
        conflict = self.client.post(
            self.list_url,
            {
                'file': SimpleUploadedFile('SKILL.md', BUILTIN_MD),
                'version': 'v1',
            },
            format='multipart',
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertFalse(Skill.objects.exists())

        detail_url = '/api/skill-hub/skills/builtin-guide/'
        self.assertEqual(
            self.client.patch(detail_url, {'tags': ['x']}, format='json').status_code,
            403,
        )
        self.assertEqual(self.client.delete(detail_url).status_code, 403)
        self.assertEqual(
            self.client.delete(
                '/api/skill-hub/skills/builtin-guide/versions/2.1.0/'
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                '/api/skill-hub/skills/builtin-guide/versions/2.1.0/publish/'
            ).status_code,
            403,
        )

    def test_missing_builtin_file_does_not_break_list(self):
        self.entry_path.unlink()
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['total'], 0)
