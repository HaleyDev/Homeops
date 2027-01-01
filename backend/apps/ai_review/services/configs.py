"""Code Review 评审 Skill 配置业务逻辑。"""

from django.db import IntegrityError, transaction

from apps.skill_hub.services import get_skill_by_name, published_version

from ..models import CodeReviewConfigEntry

MAX_REVIEW_SKILLS = 10


class ReviewConfigValidationError(ValueError):
    pass


class ReviewConfigConflictError(Exception):
    pass


def add_config_entry(skill_name, user):
    skill = get_skill_by_name(skill_name)
    if skill is None:
        raise ReviewConfigValidationError('Selected Skill does not exist in Skill Hub.')
    if published_version(skill) is None:
        raise ReviewConfigValidationError('Selected Skill has no published version.')

    try:
        with transaction.atomic():
            if CodeReviewConfigEntry.objects.count() >= MAX_REVIEW_SKILLS:
                raise ReviewConfigValidationError(
                    f'At most {MAX_REVIEW_SKILLS} Skills can be configured.'
                )
            return CodeReviewConfigEntry.objects.create(skill=skill, created_by=user)
    except IntegrityError as exc:
        raise ReviewConfigConflictError('Selected Skill is already configured.') from exc
