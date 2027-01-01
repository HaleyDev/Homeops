from django.conf import settings
from django.db import models


class CodeReviewRun(models.Model):
    """一次 AI Code Review 的完整生命周期。"""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        SUCCEEDED = "SUCCEEDED", "Succeeded"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    project_id = models.PositiveBigIntegerField()
    ref = models.CharField(max_length=255)
    sha = models.CharField(max_length=64)
    checkout_sha = models.CharField(max_length=64, null=True, blank=True)
    commit_message = models.TextField(null=True, blank=True)
    commit_author = models.CharField(max_length=255, null=True, blank=True)
    celery_task_id = models.CharField(
        max_length=255,
        unique=True,
        null=True,
        blank=True,
        help_text='Celery task ID associated with this run; empty before dispatch.',
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    summary = models.TextField(blank=True, default='')
    suggestions = models.TextField(blank=True, default='')
    findings = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            'Line-level review findings. Each item should contain file_path, '
            'line_start, line_end, severity, message, and suggestion.'
        ),
    )
    skills = models.JSONField(
        default=list,
        blank=True,
        help_text='Review Skills materialized for this run: [{"name", "version"}].',
    )
    error_message = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f'CodeReviewRun({self.id}, {self.status})'


class CodeReviewWorkspace(models.Model):
    """Filesystem workspace allocated for one code review run."""

    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        CLEANED = 'CLEANED', 'Cleaned'
        CLEANUP_FAILED = 'CLEANUP_FAILED', 'Cleanup failed'

    id = models.BigAutoField(primary_key=True)
    run = models.OneToOneField(
        CodeReviewRun,
        on_delete=models.PROTECT,
        related_name='workspace',
    )
    path = models.CharField(
        max_length=1024,
        unique=True,
        help_text='Absolute path of the workspace inside the AI Review worker.',
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    cleanup_error = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    cleaned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f'CodeReviewWorkspace({self.run_id}, {self.status})'


class CodeReviewConfigEntry(models.Model):
    """Code Review 全局评审 Skill 配置：在表中即表示每次评审需加载。"""

    id = models.BigAutoField(primary_key=True)
    skill = models.ForeignKey(
        'skill_hub.Skill',
        on_delete=models.CASCADE,
        related_name='code_review_config_entries',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='code_review_config_entries',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ai_review_config_entries'
        ordering = ['skill__name']
        constraints = [
            models.UniqueConstraint(
                fields=['skill'],
                name='uniq_ai_review_config_entry_skill',
            ),
        ]

    def __str__(self):
        return f'CodeReviewConfigEntry({self.skill_id})'
