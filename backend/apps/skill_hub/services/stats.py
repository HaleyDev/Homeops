"""Skill Hub read-only summary statistics shared with other services."""

from .. import builtin
from ..models import Skill


def get_skill_stats_summary() -> dict:
    """Return Skill counts consistent with the Skill Hub list semantics."""
    custom_count = Skill.objects.count()
    published_custom_count = Skill.objects.filter(
        published_version__isnull=False,
    ).count()
    builtin_count = len(builtin.iter_builtin_skills())
    return {
        'total_count': custom_count + builtin_count,
        'custom_count': custom_count,
        'builtin_count': builtin_count,
        'published_custom_count': published_custom_count,
    }
