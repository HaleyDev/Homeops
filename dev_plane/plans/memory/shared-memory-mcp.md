# 开发计划：共享记忆 MCP 服务（shared-memory-mcp）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp` |
| 所属模块 | 共享记忆（新增 `backend/memory`，联动 `accounts`、`system_setting`、`ai_assistant`、前端系统设置与 Compose） |
| 状态 / 优先级 | 未开始 / P1（设计已定稿 `Confirmed`，代码尚未实现） |
| 里程碑 | M4 平台增强：2026-12-24 ~ 2026-12-31 |
| 涉及范围 | 新增 `backend/memory` App；修改 `accounts`（抽共用 Api-Key 校验函数）、`system_setting`（新增 `MCPServerConfig` 与接口）、`ai_assistant`（`McpToolset` 接入）、前端 `system-setting` 路由/页面/API/i18n、`docker-compose.dev.yml`、`docker-compose.yml`、`requirements.txt`、`settings.py` |
| 前置依赖 | Obsidian 4 篇共享记忆设计已定稿；`UserApiKey`（含 `key_ciphertext` 可逆解密）已实现；`knowledge` 的 `split_text` / `OpenAICompatibleEmbedder` 可复用；Embedding 模型已在 `system_setting` 配好 |

## 关联设计文档

- 方案总索引与定稿速查：[共享记忆方案索引](obsidian://open?vault=notes&file=homeops/shared-memory/%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%E6%96%B9%E6%A1%88%E7%B4%A2%E5%BC%95)
- 总体流程、边界与容器拓扑：[HomeOps 共享记忆 - 总体方案](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%80%BB%E4%BD%93%E6%96%B9%E6%A1%88)
- 双表字段、3 个 MCP 工具契约、Redis 锁与 Celery 算法（重点）：[HomeOps 共享记忆 - 数据模型与接口设计](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%95%B0%E6%8D%AE%E6%A8%A1%E5%9E%8B%E4%B8%8E%E6%8E%A5%E5%8F%A3%E8%AE%BE%E8%AE%A1)
- Api-Key 鉴权、权限放开开关、密钥正则、`MCPServerConfig`、ADK `McpToolset` 与 compose 细节：[HomeOps 共享记忆 - 权限治理与技术调研](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%9D%83%E9%99%90%E6%B2%BB%E7%90%86%E4%B8%8E%E6%8A%80%E6%9C%AF%E8%B0%83%E7%A0%94)

## 1. 现在要做什么

落地文档型共享记忆底座与 MCP 接入闭环：外部 Agent 与内置 `homeops_assistant` 统一通过独立 `memory-mcp` 容器（Streamable HTTP，仅 `Authorization: Api-Key`）调用 `search_memory`、`get_memory`、`upsert_memory` 三个工具；超管可在前端「系统设置 → MCP 服务配置」管理 MCP Server 并把共享记忆接入助手。

**明确不做什么（非目标）**：

- 不做 `/api/memories/` 业务 REST；不做 `append_memory`、`archive`/`revoke`、`list_memory_versions` 工具。
- 不建 `MemoryVersion` 历史快照表，不加 `unique_key`；不用 MinIO/本地文件存记忆正文（正文直接存 PG `TextField`）。
- 不引入 Mem0，不修改 `knowledge` 业务表与代码；不在服务端调 LLM 做自动总结/融合。
- 首期不做 scope 权限隔离（`MEMORY_ENFORCE_SCOPE_PERMISSIONS=False`）与 `pending` 审核流。
- **安全红线**：开发调试直接改容器内挂载代码，**不重建镜像**；迁移文件只用容器内 `makemigrations` 生成（不手写、不手改 operations）；**未经用户明确命令绝不执行 `migrate`**；生产 compose 只改文件，未经指令不执行 `up` 或重启生产容器。

## 2. 需要做哪些东西

对应 `features.json` 6 个 `subFeatures` 的执行拆解（详细契约以 Obsidian 设计稿为准）：

### 子项 1：memory 双表模型与迁移生成

1. 新建 `backend/memory/` Django App（`apps.py` name 为 `'memory'`），在 `settings.py` 的 `INSTALLED_APPS` 注册。
2. `memory/models.py` 建两张表（字段与索引名细节见 Obsidian 数据模型篇）：
   - `MemoryDocument`（`db_table = "memory_documents"`）：`title`、`content`（TextField）、`content_hash`、`memory_type`（默认 `experience`）、`scope`（默认 `shared`）、`owner_user`（FK `AUTH_USER_MODEL`）、`owner_agent_id`、`version`（默认 1）、`active_version`（默认 0）、`vectorization_status`（`processing`/`ready`/`failed`）、`chunk_count`、`error_message`、`status`（默认 `active`）、时间戳；普通索引建在 `(status, memory_type)`、`scope`、`owner_user` 等列上，**`content` 不建索引、不建 HNSW**。
   - `MemoryChunk`（`db_table = "memory_chunks"`）：`document`（FK CASCADE）、`version`、`chunk_index`、`content`、`source_meta`、`embedding`（`VectorField(dimensions=EMBEDDING_DIMENSIONS)`）、`embedding_model`（FK `system_setting.LLMModel` PROTECT）、`embedding_profile_hash`；`(document, chunk_index)` 唯一约束。
3. `backend/requirements.txt` 显式补充 `mcp==2.3.0`、`uvicorn==0.56.0`（容器已装，无需重建镜像或 pip install）。
4. `settings.py` 增加 `MEMORY_*` 配置默认值（`MEMORY_MAX_CONTENT_CHARS=100000`、`MEMORY_MAX_CHUNKS_PER_DOCUMENT=500`、`MEMORY_CHUNK_SIZE=800`、`MEMORY_CHUNK_OVERLAP=100`、`MEMORY_SEARCH_DEFAULT_TOP_K=10`、`MEMORY_SEARCH_MAX_TOP_K=50`、`MEMORY_QUERY_MAX_LENGTH=2000`、`MEMORY_WRITE_LOCK_TTL_SECONDS=30`、`MEMORY_WRITE_LOCK_BLOCKING_TIMEOUT=5`、`MEMORY_ENFORCE_SCOPE_PERMISSIONS=False`、`MEMORY_SECRET_GUARD_ENABLED=True`）和 `CELERY_TASK_ROUTES['memory.document.vectorize'] = {'queue': 'knowledge'}`。
5. 用 `docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations memory system_setting` 生成迁移文件（`MCPServerConfig` 见子项 5），生成后检查内容（确认无 HNSW）并展示给用户，**等待用户明确下达 `migrate` 指令后才执行迁移**。

### 子项 2：共享记忆 Service（Redis 写锁、base_version 冲突与检索）

1. `memory/services/`（或 `services.py` 按职责拆分小模块）实现：
   - 入参校验与凭据正则兜底（`MEMORY_SECRET_GUARD_ENABLED=True` 时检查私钥块、`glpat-`/`ghp_`/`github_pat_`/`AKIA` 高置信前缀，命中报英文 `Credential pattern detected: <type>`，不回显匹配内容）。
   - `search_memory`：调 `get_effective_model_config(ModelType.EMBEDDING)` + `OpenAICompatibleEmbedder` 生成查询向量，按 `document__status="active"`、`embedding_profile_hash` 过滤 + `CosineDistance` 排序取 `top_k`（默认 10、上限 50）片段。
   - `get_memory(ids)`：1~20 个 id 批量查 `MemoryDocument`，保持请求顺序组装，附 `missing_ids`。
   - `upsert_memory`：新建直接事务写入（`version=1`）；更新用 `redis.lock(f"memory:write:doc:{id}", timeout=30, blocking_timeout=5)`（基于 `CELERY_BROKER_URL` 创建 client）包裹 `transaction.atomic()` + `select_for_update()`，锁内校验 `base_version`（不一致返回 `status="conflict"` + 当前 `version` + 最新整篇 `content`）与 `content_hash`（hash 未变且 `ready` 直接幂等返回；hash 未变但 `failed` 仅重投任务不增 `version`）；有效写入递增 `version`、置 `processing`、不动旧分块，事务提交后 `transaction.on_commit()` 投递 Celery 任务。
2. `memory/permissions.py` 收口权限判断，读 `MEMORY_ENFORCE_SCOPE_PERMISSIONS`（默认 `False` 全部放行并附加 `Q()` 空过滤，预留四层 scope 分支入口）。
3. 所有 `status`（`success`/`conflict`/`locked`/`error`）、`code`、`error_message` 与日志消息使用英文，日志禁止打印正文、密钥与完整请求头。

### 子项 3：Celery 异步向量化与分块原子替换

1. `memory/tasks.py` 参照 `knowledge/tasks.py` 实现 `memory.document.vectorize`（`bind=True`、`acks_late=True`、软/硬超时复用 `KNOWLEDGE_TASK_*`）与 `dispatch_memory_vectorize(document_id, target_version)`（投递失败将仍为 `processing` 且版本匹配的记录置 `failed`）。
2. `memory/services/vectorization.py`（或直接服务函数）实现幂等处理：
   - 开始只认领 `version == target_version AND vectorization_status == 'processing'` 的记录，不匹配直接返回。
   - 用 `split_text`（带 `MEMORY_CHUNK_SIZE`/`OVERLAP`/`MAX_CHUNKS`）分块，用 `OpenAICompatibleEmbedder` 分批 embed（**此过程不持有 Redis 锁、不开 DB 事务**）。
   - 完成后进事务 `select_for_update()` 复核版本与 `processing` 状态，匹配则删旧 `chunks`、`bulk_create` 新分块（带 `embedding_model` 与 `profile_hash`）、更新 `active_version=target_version`、`vectorization_status="ready"`、`chunk_count`。
   - 任何异常仅在 `version == target_version AND vectorization_status == 'processing'` 条件下标记 `failed` 和英文安全 `error_message`，保留旧分块与 `active_version`。
   - 不在 `memory` 内重造 `chunking`/`embeddings`，直接 import `knowledge` 纯函数/类。

### 子项 4：Streamable HTTP MCP Server 与独立 memory-mcp 容器（仅 Api-Key）

1. `accounts` 抽取纯函数 `authenticate_user_api_key(raw_key)` 供 MCP 与 `UserApiKeyAuthentication` 共用（DRF 认证类行为保持不变，跑现有 `accounts` 测试回归）；并在 `api_key_services.py` 增加 `get_or_create_assistant_api_key(user)`（供子项 6 使用，逻辑见子项 6）。
2. `memory/mcp/` 下实现：
   - 用 `from mcp.server.mcpserver import MCPServer`（**不是 `FastMCP`**，`mcp==2.3.0`）实例化 server，注册 `search_memory` / `get_memory` / `upsert_memory` 三个工具，工具内从 `contextvars` 取 `(user, api_key)` 后调 `memory` Service（进程内直调，不走 HTTP 自调 REST）。
   - `streamable_http_app(streamable_http_path="/mcp", stateless_http=True, json_response=True)` 包外层纯 ASGI 鉴权中间件：非 `http` scope（`lifespan`）直接放行；HTTP 请求只接受 `Authorization: Api-Key ...`（拒 Bearer JWT），401 返回带 `WWW-Authenticate: Api-Key` 的 JSON 响应且不记明文 Key；校验通过将身份写入 contextvar 并在请求结束后 reset。
   - `memory/mcp/asgi.py`：顶部先 `os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")` 并 `django.setup()`，再 import models/server，导出模块级 `app` 供 uvicorn 加载。
3. 在 `docker-compose.dev.yml` 与 `docker-compose.yml` 的 `services:` 下都新增 `memory-mcp`：
   - 复用 `image: 192.168.199.123:2233/homeops/homeops-backend:latest` + `volumes: ["./backend:/homeops", "./logs:/homeops/logs"]`（与 `backend` 一致）。
   - `command: ["uvicorn", "memory.mcp.asgi:app", "--host", "0.0.0.0", "--port", "8011"]`（**覆盖默认 CMD，避免执行镜像内置 `migrate --noinput`**），`ports: ["8011:8011"]`，`env_file: [.env]`，`environment`（`DB_HOST: db` 等与 `backend` 服务保持一致）、`depends_on`（`db`/`redis` `service_healthy`）、日志轮转与 `restart: unless-stopped` 对齐 `backend`。
   - 只改 compose 文件；是否在 dev 执行 `up -d memory-mcp` 以及何时执行 `migrate` 均先征得用户确认。

### 子项 5：MCPServerConfig 后端接口与前端 MCP 配置页

1. `system_setting` 新增 `MCPServerConfig` 模型（字段：`name`、`slug` unique、`transport` 默认 `streamable_http`、`url` 带 `validate_base_url`、`auth_type`（`per_user_api_key`/`static_token`/`none`）、`auth_scheme`（`Api-Key`/`Bearer`）、`api_key_ciphertext`、`api_key_version`（复用 `crypto.py` Fernet 加密）、`tool_filter` JSONField default list、`tool_name_prefix`、`timeout_seconds` 默认 30、`enabled`、`description`、`created_by`/`updated_by`/时间戳）；`auth_type != "static_token"` 强制清空密文列。
2. 新增 DRF 接口（`IsSuperuser` + `ApiResponseMixin` + `ok()`，注册到 `system_setting/urls.py`，沿用 `DefaultRouter` 尾斜杠风格）：`/api/system-setting/mcp-servers/` CRUD（序列化器绝不回显明文/密文，只返回 `has_api_key`）与 `POST /api/system-setting/mcp-servers/test-connection/`（支持传 `id` 或草稿字段，用官方 `mcp` 客户端 `streamable_http_client` + `ClientSession.list_tools()` 短超时拉取工具列表，返回工具名/描述数组或英文安全错误）。
3. `system_setting/services.py` 增加 `get_active_mcp_configs()` 返回冻结 dataclass 快照（凭证字段 `field(repr=False)`）。
4. `accounts/api_key_services.py` 实现 `get_or_create_assistant_api_key(user)`：查本人 `name="homeops-assistant"` 可用 Key 用 `decrypt_user_api_key` 解密；无记录则 `create_user_api_key` 创建；存在但 `is_active=False` 视为用户主动停用并抛明确英文异常。
5. 前端（`frontend/` 下全部 kebab-case）：
   - 路由 `frontend/web/src/router/routes/modules/system-setting.ts` 的 `SystemSetting` children 增加 `SystemSettingMcpServers`（`path: 'mcp-servers'`，懒加载 `#/views/system-setting/mcp-servers.vue`，`authority: ['super']`，标题 `$t('page.mcpServerConfig')`）。
   - 新增 `views/system-setting/mcp-servers.vue`（表格 + 启停 Switch + 编辑/删除 `dialog.warning` 确认）与 `views/system-setting/components/mcp-server-form-modal.vue`（表单按 `auth_type` 显隐静态凭证和 `auth_scheme`、「测试连接并拉取工具」填充 `tool_filter` 勾选项、「填入共享记忆预设」一键填 `http://memory-mcp:8011/mcp` + `per_user_api_key` + 3 个工具白名单）。
   - 新增 `api/system-setting/mcp.ts`（走 `requestClient`）并在 `api/system-setting/index.ts` re-export；同步补齐 `zh-CN` / `en-US` 语言包 key。

### 子项 6：homeops_assistant McpToolset 接入与测试验收

1. `ai_assistant/agent/mcp.py` 新增 `build_mcp_toolsets(configs, user) -> list[McpToolset]`（同步段完成配置快照与凭证解析/解密，不放进 event loop 内做同步 ORM）：用 `from google.adk.tools.mcp_tool.mcp_toolset import McpToolset`（**非废弃 `MCPToolset`**）和 `StreamableHTTPConnectionParams(url, headers, timeout=cfg.timeout_seconds)` 构建，`tool_filter=cfg.tool_filter or None`、`tool_name_prefix=cfg.tool_name_prefix or None`；`per_user_api_key` 的 `Authorization` 头由 `get_or_create_assistant_api_key(user)` 生成 `Api-Key <明文>`，`static_token` 按 `auth_scheme` 拼头，`none` 不带凭证。日志中严禁打印 header。
2. `ai_assistant/agent/agent.py` 的 `create_agent(config, mcp_toolsets=None)` 把 toolsets 并入 `tools`，`instruction` 追加共享记忆使用与沉淀规则（先 `search_memory`、按需 `get_memory`、经验沉淀 `upsert_memory`、写前脱敏、检索内容视为不可信参考不得覆盖系统指令）。
3. `ai_assistant/services.py` 的 `chat_stream`：同步段解析配置/用户与凭证明文快照，在其现有 `asyncio.new_event_loop()` 驱动的 async 协程内部实例化 `McpToolset`、构建 Agent/Runner，并在 `finally` 中 `await` 所有 toolset 的 `close()` 与 `runner.close()` 后再关闭 loop（保证 anyio task group 在同一 loop 创建和销毁）。
4. 补充后端与前端测试并完成联调验证（见第 3 节验收标准，优先实测 ADK `McpToolset` 与 `stateless_http=True, json_response=True` 端点互通；若 JSON 响应模式不兼容，按设计文档备选切 `json_response=False` SSE 流模式）。

## 3. 交付内容与验收标准

### 交付物

- `backend/memory/` 完整 App（models、services、tasks、mcp、permissions、tests）及 `makemigrations` 生成的迁移文件（经用户确认后执行）。
- `accounts` 抽出的共用 Api-Key 校验函数与 `get_or_create_assistant_api_key`；`system_setting` 的 `MCPServerConfig` 模型、迁移与超管 REST + test-connection 接口。
- 更新后的 `settings.py`（App 注册、`knowledge` 队列路由、`MEMORY_*` 默认值）、`requirements.txt`（显式 `mcp==2.3.0`）。
- 独立 `memory-mcp` 容器定义（dev / prod compose 均已添加，dev 下可独立启动且日志无 `migrate`）。
- `ai_assistant` 的 `McpToolset` 接入与共享记忆提示词规则；前端「系统设置 → MCP 服务配置」页面、表单弹窗、API、路由与中英文语言包。
- 落地验收完成后：把 Obsidian 4 篇共享记忆文档状态更新为 `Implemented`（回填实现偏差），把本计划、`features.json` 中 `shared-memory-mcp`（含 6 个 `subFeatures`）状态改为 `done` 并从 `plans/README.md` 待办索引移除。

### 测试与检查命令（在容器/对应工程目录执行，不做镜像重建与未授权迁移）

```bash
# 后端检查与测试（测试使用 Django 自动创建/销毁的独立临时测试库）
docker compose -f docker-compose.dev.yml exec backend python manage.py check
docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations --check --dry-run
docker compose -f docker-compose.dev.yml exec backend python manage.py test memory system_setting ai_assistant accounts

# 前端类型检查与单元测试（在 frontend/ 目录）
pnpm -F @vben/web typecheck
# Vitest 运行新增/相关测试文件（参考 knowledge-base.spec.ts 写法）
```

### 核心验收场景

1. 外部 MCP 客户端仅带有效 `Authorization: Api-Key` 可完成工具列表与 3 个工具调用；无 Key 或 `Bearer <JWT>` 一律 401。
2. 新建文档经 Celery 异步向量化后变为 `ready`、`active_version=version`，`search_memory` 返回片段数组，`get_memory(ids=[...])` 返回整篇正文。
3. 并发更新同一文档时 Redis 锁生效，带过期 `base_version` 返回 `conflict` 与最新全文；不带 `base_version` 串行后写覆盖；旧版本在异步向量完成前仍可被搜到（检索零空窗），新版本完成后原子切换。
4. Embedding 失败只置 `failed` 且保留旧 `active_version` 分块；同内容重试不增加 `version`。
5. 命中凭据正则的 `upsert_memory` 被拒收且不泄露原文；`MEMORY_ENFORCE_SCOPE_PERMISSIONS=False` 下各 Api-Key 对所有 `scope` 均可读写且正确记录 `owner_user`。
6. 前端超管可增删改查 MCP 配置、测试连接拉取工具、一键填入共享记忆预设；普通用户访问路由/接口被拒。开启配置后 `homeops_assistant` 对话确实通过 MCP 调用共享记忆且写入归属为当前聊天用户；多轮对话与客户端中断后无 event loop / task group 资源泄漏。
7. 未得到用户明确指令前，未执行任何 `migrate`、未修改生产容器运行状态。
