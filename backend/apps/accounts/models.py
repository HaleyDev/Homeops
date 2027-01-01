from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from rest_framework_api_key.models import AbstractAPIKey


class User(AbstractUser):
    """HomeOps 用户模型

    gitlab_sub 存放 GitLab OIDC id_token 中的 sub claim
    （GitLab 给每个用户分配的全局唯一、永不变更标识）。

    GitLab 登录时按它查找或创建本地用户：
    - 首次登录：创建 User 并写入 gitlab_sub
    - 再次登录：按 gitlab_sub 复用同一 User，不重复建档

    允许为 null：账号密码创建的本地用户（如管理员）可以不绑定 GitLab。
    """

    gitlab_sub = models.CharField(
        max_length=255,
        unique=True,
        null=True,
        blank=True,
        help_text='GitLab OIDC sub claim，用于绑定 GitLab 账号；本地用户可为空',
    )

    def __str__(self):
        return self.username


class UserApiKey(AbstractAPIKey):
    """绑定用户的 API Key 模型

    继承 AbstractAPIKey 提供的 id、prefix、hashed_key、created、name、
    revoked、expiry_date 字段（继承的 revoked 列固定保持默认 False，业务不使用）；
    明文 Key 不落库，额外保存 Fernet 密文供超管 reveal，并用 is_active 作为可逆启停开关。
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='user_api_keys',
        help_text='绑定用户，用户删除时关联 Key 一并删除',
    )
    key_ciphertext = models.TextField(
        help_text='明文 Key 经 Fernet 加密后的密文',
    )
    is_active = models.BooleanField(
        default=True,
        help_text='启用开关，停用后该 Key 无法通过认证，可随时重新启用',
    )

    class Meta:
        ordering = ['-created']
        verbose_name = 'User API key'
        verbose_name_plural = 'User API keys'
        indexes = [
            models.Index(fields=['user', 'is_active']),
        ]

    def __str__(self):
        return self.name
