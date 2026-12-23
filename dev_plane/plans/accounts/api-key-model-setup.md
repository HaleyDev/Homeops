# 开发计划：API Key 依赖接入与模型迁移（accounts-api-key / 子项 1）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `accounts-api-key`（子 Feature：依赖与模型） |
| 所属模块 | 账户与认证（backend/accounts + backend/settings.py） |
| 状态 / 优先级 | 已完成 / P1（迁移 `0002_userapikey` 已在容器内生成并应用） |
| 里程碑 | M4 平台增强：2026-12-22 ~ 2027-01-05 |
| 涉及范围 | `requirements.txt`、`settings.py`、容器依赖、`UserApiKey` 模型与迁移 |
| 前置依赖 | 无（首个执行子项） |

## 关联设计文档

- [API Key 鉴权设计](obsidian://open?vault=notes&file=homeops/accounts-auth/api-key-auth-design)：第 3 节（表字段、索引）、第 5.1 节（Model 与迁移）、第 5.8 节（配置）、第 6 节（依赖与 Django 6.1 兼容性说明）。

## 现在要做什么

把 `djangorestframework-api-key` 接入项目并建立 `UserApiKey` 数据表，验证其在当前 Django 6.1 / Python 3.13 环境下可用，为后续认证与管理接口提供存储基础。

明确不做：不写认证类、不写业务视图、不改 `ai_review` 权限。

## 需要做哪些东西

1. **依赖声明**：在 `backend/requirements.txt` 追加 `djangorestframework-api-key==3.1.0`（项目统一 `==` 锁版本）。
2. **容器内依赖落地**：因 `backend` 与 `celery-worker` 共用 `settings.py`，两个容器都必须能 import 该包；编码前与用户确认采用「两个容器内临时 `pip install djangorestframework-api-key==3.1.0`」还是「重建后端镜像」，未确认前不擅自重建镜像或改 Compose。
3. **settings 注册**：
   - `backend/backend/settings.py` 的 `INSTALLED_APPS` 第三方段加 `'rest_framework_api_key'`（本步只加这一项，`DEFAULT_AUTHENTICATION_CLASSES` 留给子项 3 修改，避免中间态认证链报错）。
4. **模型实现**：在 `backend/accounts/models.py` 新增 `class UserApiKey(AbstractAPIKey)`（继承 `rest_framework_api_key.models.AbstractAPIKey`）：
   - 字段：`user`（`ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='user_api_keys')`）、`key_ciphertext`（`TextField`）、`is_active`（`BooleanField(default=True)` 可逆启停开关）；不单独存 `key_version` 版本列；继承的 `revoked` 列保持默认 `False`，业务不使用；
   - `Meta`：`ordering = ['-created']`、`verbose_name = 'User API key'`、`verbose_name_plural = 'User API keys'`，索引 `models.Index(fields=['user', 'is_active'])`；
   - 不在 `accounts/admin.py` 注册该模型（防止绕过业务接口生成无密文的 Key）。
5. **迁移生成与核对（全部在容器内执行）**：
   - 先 `python manage.py showmigrations` 核对当前未应用迁移，确认不会连带执行无关积压迁移；
   - `python manage.py makemigrations accounts` 生成迁移文件并检查内容（只新增 `accounts_userapikey` 表，不改既有表）；
   - `python manage.py migrate` 应用迁移（含库自带的 `rest_framework_api_key_apikey` 内置空表，业务不使用该空表）。
6. **兼容性验证**：容器内执行 `python manage.py check`，确认第三方库在 Django 6.1 下无系统检查报错。

## 交付内容

- 更新后的 `backend/requirements.txt`、`backend/backend/settings.py`（仅 `INSTALLED_APPS`）、`backend/accounts/models.py`。
- 由容器命令生成的 `accounts/migrations/0002_...py` 迁移文件，且迁移已应用到开发库。
- `python manage.py check` 通过记录。

## 验收标准

- 容器内 `python manage.py shell` 可 `from accounts.models import UserApiKey`，`UserApiKey._meta.db_table == 'accounts_userapikey'`，表包含全部继承字段与 3 个新增字段（`user`、`key_ciphertext`、`is_active`）。
- `UserApiKey` 未注册到 Django admin；`accounts_user` 删除时数据库级联删除关联 Key（由外键约束保证）。
- `backend` 与 `celery-worker` 容器内均能正常启动/运行 Django 管理命令，无 `ModuleNotFoundError`。
