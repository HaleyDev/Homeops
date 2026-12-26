from django.db import models


class CodeReviewRun(models.Model):
    """一次 AI Code Review 执行及其完整生命周期。"""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        RUNNING = 'RUNNING', 'Running'
        SUCCEEDED = 'SUCCEEDED', 'Succeeded'
        FAILED = 'FAILED', 'Failed'
        CANCELLED = 'CANCELLED', 'Cancelled'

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

    # AI 输出的总体结论、改进建议和可定位到代码行的评审项。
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
