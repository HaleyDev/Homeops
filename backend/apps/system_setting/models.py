from django.conf import settings
from django.db import models
from django.db.models import Q

from .validators import validate_base_url, validate_non_sensitive_config


class ModelType(models.TextChoices):
    TEXT = "text", "文本模型"
    EMBEDDING = "embedding", "Embedding 模型"


class SelectionCategory(models.TextChoices):
    TEXT = "text", "文本模型"
    EMBEDDING = "embedding", "Embedding 模型"
    CODE = "code", "代码模型"


EMBEDDING_DIMENSIONS = 2048


class LLMProvider(models.Model):
    class Protocol(models.TextChoices):
        OPENAI_COMPATIBLE = "openai_compatible", "OpenAI 兼容接口"
        ANTHROPIC_COMPATIBLE = "anthropic_compatible", "Anthropic 兼容接口"

    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=50, unique=True)
    protocol = models.CharField(
        max_length=32,
        choices=Protocol.choices,
        default=Protocol.OPENAI_COMPATIBLE,
    )
    base_url = models.CharField(max_length=500, validators=[validate_base_url])
    api_key_ciphertext = models.TextField(blank=True, default="")
    api_key_version = models.CharField(max_length=16, blank=True, default="")
    is_active = models.BooleanField(default=True)
    extra_config = models.JSONField(
        default=dict,
        blank=True,
        validators=[validate_non_sensitive_config],
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_llm_providers",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_llm_providers",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "LLM 供应商"
        verbose_name_plural = "LLM 供应商"

    def __str__(self):
        return self.name


class LLMModel(models.Model):
    provider = models.ForeignKey(
        LLMProvider,
        on_delete=models.CASCADE,
        related_name="models",
    )
    model_key = models.CharField(max_length=160)
    display_name = models.CharField(max_length=100)
    model_type = models.CharField(max_length=20, choices=ModelType.choices)
    dimensions = models.PositiveIntegerField(null=True, blank=True)
    parameters = models.JSONField(
        default=dict,
        blank=True,
        validators=[validate_non_sensitive_config],
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["provider_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "model_key", "model_type"],
                name="uniq_llm_provider_model_type",
            ),
            models.CheckConstraint(
                condition=Q(
                    model_type=ModelType.EMBEDDING,
                    dimensions=EMBEDDING_DIMENSIONS,
                )
                | Q(model_type=ModelType.TEXT, dimensions__isnull=True),
                name="llm_model_dimensions_valid",
            ),
        ]
        verbose_name = "LLM 模型"
        verbose_name_plural = "LLM 模型"

    def clean(self):
        if (
            self.model_type == ModelType.EMBEDDING
            and self.dimensions != EMBEDDING_DIMENSIONS
        ):
            from django.core.exceptions import ValidationError

            raise ValidationError(
                {"dimensions": "Embedding models must use exactly 2048 dimensions."}
            )
        if self.model_type == ModelType.TEXT and self.dimensions is not None:
            from django.core.exceptions import ValidationError

            raise ValidationError(
                {"dimensions": "Text models must not configure dimensions."}
            )

    def __str__(self):
        return f"{self.provider.name} / {self.display_name}"


class LLMModelSelection(models.Model):
    category = models.CharField(
        max_length=20,
        choices=SelectionCategory.choices,
        unique=True,
    )
    model = models.ForeignKey(
        LLMModel,
        on_delete=models.PROTECT,
        related_name="selections",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category"]
        verbose_name = "LLM 模型选择"
        verbose_name_plural = "LLM 模型选择"

    def __str__(self):
        return f"{self.get_category_display()} / {self.model.display_name}"


class Notification(models.Model):
    """Generic cross-domain notification record written via system_setting services."""

    STATUS_UNREAD = "unread"
    STATUS_READ = "read"
    STATUS_CHOICES = [
        (STATUS_UNREAD, "未读"),
        (STATUS_READ, "已读"),
    ]

    event_type = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=200)
    content = models.CharField(max_length=500, blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="system_notifications",
    )
    actor_name = models.CharField(max_length=150, blank=True, default="")
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="recipient_notifications",
        verbose_name="指定接收人",
        help_text="为空表示全员可见，非空表示仅指定用户可见",
    )
    link = models.CharField(max_length=500, blank=True, default="")
    extra_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "消息通知"
        verbose_name_plural = "消息通知"

    def __str__(self):
        return f"{self.event_type}: {self.title}"


class NotificationReadStatus(models.Model):
    """Per-user read receipt for a notification."""

    notification = models.ForeignKey(
        Notification,
        on_delete=models.CASCADE,
        related_name="read_statuses",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_read_statuses",
    )
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["notification", "user"],
                name="uniq_notification_read_per_user",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "notification"],
                name="idx_notification_read_user",
            ),
        ]
        verbose_name = "通知已读记录"
        verbose_name_plural = "通知已读记录"
