from unittest.mock import patch

from django.test import TestCase

from ..models import Skill, SkillVersion
from ..services import get_skill_stats_summary


class SkillStatsSummaryTests(TestCase):
    @patch('apps.skill_hub.services.stats.builtin.iter_builtin_skills')
    def test_counts_custom_published_and_builtin_skills(self, iter_builtin):
        iter_builtin.return_value = [{'name': 'builtin-a'}, {'name': 'builtin-b'}]
        Skill.objects.create(name='unpublished-skill')
        published = Skill.objects.create(name='published-skill')
        version = SkillVersion.objects.create(
            skill=published,
            version='1.0.0',
            description='Published skill',
            source_type=SkillVersion.SourceType.SKILL_MD,
            original_filename='SKILL.md',
            storage_key='stats/test-1.0.0.zip',
            archive_name='skill.zip',
            size_bytes=128,
            file_count=1,
        )
        published.published_version = version
        published.save(update_fields=['published_version', 'updated_at'])

        result = get_skill_stats_summary()

        self.assertEqual(
            result,
            {
                'total_count': 4,
                'custom_count': 2,
                'builtin_count': 2,
                'published_custom_count': 1,
            },
        )
