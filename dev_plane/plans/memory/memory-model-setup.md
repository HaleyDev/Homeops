# 开发计划：App 骨架与双表模型迁移（`shared-memory-mcp` / 子项 1）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（子 Feature：模型与迁移） |
| 所属模块 | 共享记忆（`backend/apps/memory` + `backend/backend/settings.py`） |
| 状态 / 优先级 | 已完成 / P1（已随模型与 Web 管理落地） |
| 里程碑 | M4 平台增强：2026-12-27 ~ 2026-12-31 |
| 涉及范围 | 新建 `backend/apps/memory/`；`settings.py` 注册 App 与 `MEMORY_*` 配置、`CELERY_TASK_ROUTES`；生成迁移文件 |
| 前置依赖 | 无（首个执行子项）；遵守 `AGENTS.md` 1.3 目录规范与 4.1 数据库红线 |

## 关联设计文档

- [数据模型与接口设计 第 1、2 节](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%95%B0%E6%8D%AE%E6%A8%A1%E5%9E%8B%E4%B8%8E%E6%8E%A5%E5%8F%A3%E8%AE%BE%E8%AE%A1)（字段、约束与索引契约；路径按 `apps/memory` 修正）
- [总体方案 第 6 节](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%80%BB%E4%BD%93%E6%96%B9%E6%A1%88)（`MEMORY_*` 配置项）

## 现在要做什么

建立符合 `AGENTS.md` 1.3 规范的 `apps.memory` Django App，定义 `MemoryDocument` / `MemoryChunk` 两张表（主表含 `tags` 标签数组字段）与运行时配置，并用命令生成迁移文件（**不执行 `migrate`**）。

> **进度（2026-12-29）**：App 骨架（`startapp` 生成后按规范改分层）、2 个 Model 与 `migrations/0001_initial.py`（tags GIN 索引） 已由容器内 `makemigrations memory` 生成（未执行 `migrate`）；剩余 `MEMORY_*` settings 与 `CELERY_TASK_ROUTES` 待配置。
> **设计定稿（2026-12-29 已获用户确认）**：不建 `MemoryCategory` 分类表、也不保留固定 `memory_type` 枚举，统一改为 `MemoryDocument.tags` JSONField（`default=list`）+ `GinIndex`；另加 `platform` CharField(128, default='') 标记适用机器（空串=通用）。为支持 `GinIndex`，`settings.py` 的 `INSTALLED_APPS` 已加框架自带的 `'django.contrib.postgres'`。

明确不做：不写 Service / 视图 / REST、不执行 `migrate`、不手写迁移文件、不动 `mcp_gateway` 模型与未应用的 `0001_initial`。

## 需要做哪些东西

1. **App 骨架**：在 `backend/apps/memory/` 下建 `__init__.py`、`apps.py`（`name = 'apps.memory'`，label 保持默认 `memory`）、`models.py`、`urls.py`（空 `urlpatterns` 备用或暂不接根路由）、`services/__init__.py`、`views/__init__.py`、`serializers/__init__.py`、`migrations/__init__.py`、`tests/__init__.py`。`apps.py` 无需像 `demo_app` 那样额外处理 MCP（`autodiscover_mcp_domains` 会自动 import `apps.memory.mcp`）。
2. **注册与配置**：`backend/backend/settings.py`：
   - `INSTALLED_APPS` 本项目段加 `'apps.memory'`。
   - `CELERY_TASK_ROUTES` 增加 `'memory.document.vectorize': {'queue': 'knowledge'}`（现有 worker 已消费 `knowledge`，不改 Compose `--queues`）。
   - 新增环境变量可覆盖的配置项：`MEMORY_MAX_CONTENT_CHARS=100000`、`MEMORY_MAX_CHUNKS_PER_DOCUMENT=500`、`MEMORY_CHUNK_SIZE=800`、`MEMORY_CHUNK_OVERLAP=100`、`MEMORY_SEARCH_DEFAULT_TOP_K=10`、`MEMORY_SEARCH_MAX_TOP_K=50`、`MEMORY_QUERY_MAX_LENGTH=2000`、`MEMORY_WRITE_LOCK_TTL_SECONDS=30`、`MEMORY_WRITE_LOCK_BLOCKING_TIMEOUT=5`、`MEMORY_ENFORCE_SCOPE_PERMISSIONS=False`（布尔解析注意 `'true'/'1'` 字符串处理）、`MEMORY_SECRET_GUARD_ENABLED=True`、`MEMORY_ASSISTANT_TOOLS_ENABLED=True`。
3. **`MemoryDocument`（`db_table = "memory_documents"`）**：
   - `title` CharField(200)、`content` TextField（不建索引）、`content_hash` CharField(64)；
   - `tags` JSONField(default=list, blank=True)（字符串数组，自由标签，配 `GinIndex` 支持 `tags__contains` 过滤）替代原 `memory_type`；
   - `platform` CharField(128, blank=True, default='')（空串=通用，非空=机器标识/hostname）；`scope` CharField(32, default=`'shared'`)；
   - `owner_user` FK `settings.AUTH_USER_MODEL`（CASCADE，`related_name='memory_documents'`）（不设 `owner_agent_id`：当前无 Agent 表，归属统一看 `owner_user`）；
   - `version` PositiveIntegerField(default=1)、`active_version` PositiveIntegerField(default=0)、`vectorization_status` CharField(16, choices=`processing`/`ready`/`failed`, default=`processing`)、`chunk_count` PositiveIntegerField(default=0)、`error_message` CharField(500, blank=True, default=`''`)、`status` CharField(16, default=`'active'`)、`created_at`/`updated_at`；
   - 索引：`(status, platform)`、`(scope)`、`-updated_at` + `tags` 的 `GinIndex`（`owner_user` 走外键自动索引）（索引名 ≤30 字符）；CheckConstraint 校验 `vectorization_status` 枚举（可补 `version >= 1`、`active_version >= 0`）；不建 `unique_key`、不建历史版本表。
4. **`MemoryChunk`（`db_table = "memory_chunks"`）**：
   - `document` FK `MemoryDocument`（CASCADE，`related_name='chunks'`）、`version` PositiveIntegerField、`chunk_index` PositiveIntegerField、`content` TextField、`source_meta` JSONField(default=dict, blank=True)；
   - `embedding` `pgvector.django.VectorField(dimensions=EMBEDDING_DIMENSIONS)`（从 `apps.system_setting.models` 导入 `EMBEDDING_DIMENSIONS`=2048）；
   - `embedding_model` FK `'system_setting.LLMModel'`（`on_delete=PROTECT`，`related_name='memory_chunks'`）、`embedding_profile_hash` CharField(64)；
   - 约束：`(document, chunk_index)` UniqueConstraint、`chunk_index >= 0` 等 CheckConstraint；普通索引按需加 `(embedding_profile_hash, document)`；**严禁 HNSW 索引**（2048 维超 pgvector HNSW 2000 维上限）。
5. **命令生成并核对迁移（仅生成文件）**：
   ```bash
   docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations memory
   docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations --check --dry-run
   docker compose -f docker-compose.dev.yml exec backend python manage.py check
   ```
   - 生成后 Read 检查迁移文件：只含 `memory_documents` / `memory_chunks`（含 `tags` GIN 索引），无 HNSW/`Opclass`、无外键误指、无其他 App 字段被顺带改动。
   - 提醒用户：开发库当前还有 `mcp_gateway.0001_initial` 未应用；如需让记忆表落库，向用户明确说明后**等待用户明确下达** `python manage.py migrate memory`（仅迁移 memory，不连带无关迁移）命令。单元测试可用 Django 自动创建的独立临时测试库验证，但运行前须确认容器内 `DATABASES['default']` 指向本地开发 `db` 而非外部真实库。

## 交付内容与验收标准

- `apps.memory` 目录结构、`settings.py` 注册与配置、命令生成的迁移文件通过检查。
- `manage.py check` 与 `makemigrations --check --dry-run` 无报错；未执行未经授权的 `migrate`。
