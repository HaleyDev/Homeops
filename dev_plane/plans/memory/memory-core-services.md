# 开发计划：共享记忆核心 Service（`shared-memory-mcp` / 子项 2）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（子 Feature：核心 Service） |
| 所属模块 | 共享记忆（`backend/apps/memory/services/`、`permissions.py`） |
| 状态 / 优先级 | 进行中 / P1（基础校验、CRUD 复用、整篇检索与写服务已实现；密钥正则拦截留待后续阶段；`base_version` 乐观锁经用户确认不做） |
| 里程碑 | M4 平台增强：2026-12-27 ~ 2026-12-31 |
| 涉及范围 | `services/`（`exceptions.py`、`validation.py`、`upsert.py`/`write.py`、`retrieval.py` 或 `read.py`，`__init__.py` 统一导出）、`permissions.py`；与 Celery 投递函数的接口约定 |
| 前置依赖 | 子项 1（模型与 `MEMORY_*` settings）；`knowledge` `split_text`/`OpenAICompatibleEmbedder` 与 `system_setting.get_effective_model_config` 可复用 |

## 关联设计文档

- [数据模型与接口设计 第 3、4 节](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%95%B0%E6%8D%AE%E6%A8%A1%E5%9E%8B%E4%B8%8E%E6%8E%A5%E5%8F%A3%E8%AE%BE%E8%AE%A1)（并发伪代码与 3 个工具入参/返回契约）
- [权限治理与技术调研 第 1.3、2、3 节](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%9D%83%E9%99%90%E6%B2%BB%E7%90%86%E4%B8%8E%E6%8A%80%E6%9C%AF%E8%B0%83%E7%A0%94)（scope 开关、密钥正则、pgvector 检索）

## 现在要做什么

实现与入口解耦的业务 Service：外部 MCP 薄壳与内部本地方法工具共用同一组函数，只通过显式参数传入 `user`（身份绝不来自模型入参）。返回统一 `dict`，`status ∈ {'success','conflict','locked','error'}`，所有 `code` 与 `error_message` 为英文。

明确不做：Service 内不调 LLM 提炼正文；不在 `upsert` 同步请求里做 Embedding；不建 REST；不把 scope 权限强制拦截打开；不实现未开放的 `MCPDomainExposure` 过滤。

## 需要做哪些东西

1. **Service 签名约定**（供 MCP 薄壳与本地工具共用）：
   - `upsert_memory_service(*, user, content, title=None, id=None, base_version=None, tags=None, platform=None, scope=None) -> dict`
   - `search_memory_service(*, user, query, top_k=None, tags=None, platform=None, scope=None) -> dict`
   - `get_memory_service(*, user, ids) -> dict`
   - 外部 MCP 调用：`user=ctx.user`；本地工具调用：`user` 为闭包绑定用户。
2. **参数与密钥校验（`validation.py`）**：
   - `content` 非空且 `len <= MEMORY_MAX_CONTENT_CHARS`，超限返回 `status='error'`, `code='memory_content_too_large'`（绝不截断入库）；`title` trim 后新建必填、1~200 字符（`memory_invalid_title`）；`tags` 非 None 时须为字符串数组（去重去空白，建议 ≤20 个、单个 ≤50 字符，非法报 `memory_invalid_tags`）；`platform` 限 ≤128 字符；`scope` 非空字符串；`top_k` 限 1~`MEMORY_SEARCH_MAX_TOP_K`；`query` trim 非空且 ≤ `MEMORY_QUERY_MAX_LENGTH`；`ids` 为 1~20 个正整数（去重保留首次出现顺序）。
   - 凭据正则（`MEMORY_SECRET_GUARD_ENABLED=True` 时）：私钥块头 `-----BEGIN [A-Z ]*PRIVATE KEY-----`、GitLab `glpat-[A-Za-z0-9_\-]{20,}`、GitHub `ghp_[A-Za-z0-9]{36,}` / `github_pat_[A-Za-z0-9_]{20,}`、AWS `AKIA[0-9A-Z]{16}`。命中整条拒收：返回 `code='memory_secret_detected'`，`error_message` 只写模式名（如 `'Credential pattern detected: gitlab_token.'`），**不回显命中串、不入库、不写日志正文**。
3. **权限入口（`permissions.py`）**：
   - 提供 `apply_visibility_filter(queryset, user)`、`can_read(user, doc)`、`can_write(user, doc)`；`MEMORY_ENFORCE_SCOPE_PERMISSIONS=False`（默认）直接返回原 queryset / True；预留 `True` 时四层 scope 分支入口（本期不展开 `project_shared` 复杂规则）。
4. **`upsert_memory`（`write.py`）**：
   - `owner_user = user`（不记录 `owner_agent_id`）；`content_hash = sha256(content.encode('utf-8')).hexdigest()`。
   - **新建（`id is None`）**：`transaction.atomic()` 内创建（`version=1`, `active_version=0`, `vectorization_status='processing'`），`transaction.on_commit` 调 `dispatch_memory_vectorize(doc.id, 1)`（子项 3 实现）；投递失败返回 `status='error'`, `code='memory_dispatch_failed'`。
   - **更新（传 `id`）**：用基于 `settings.CELERY_BROKER_URL` 创建的 Redis 客户端 `redis.lock(f'memory:write:doc:{id}', timeout=settings.MEMORY_WRITE_LOCK_TTL_SECONDS, blocking_timeout=settings.MEMORY_WRITE_LOCK_BLOCKING_TIMEOUT)`；抢锁失败（`LockError`）返回 `{'status': 'locked', 'code': 'memory_write_locked', 'id': id}`。
   - **锁内只做短 DB 事务**（`transaction.atomic()` + `select_for_update().get(pk=id, status='active')`，不存在返回 `memory_not_found`）：
     - `base_version is not None and base_version != doc.version`：不改任何字段，返回 `status='conflict'`, `code='memory_version_conflict'`, 当前 `version`、`active_version`、最新整篇 `content` 与英文 `error_message`；
     - `content_hash` 未变且标签/标题未变：`ready` 直接幂等返回（`unchanged=True`）；非 `ready` 置 `processing`、清 `error_message` 并 `on_commit` 重投 `(doc.id, doc.version)`（**不增 version**）；
     - 有效变更：更新传入的非 None 字段、`version += 1`、`vectorization_status='processing'`、`error_message=''`，`on_commit` 投递 `(doc.id, doc.version)`。
5. **`search_memory`（`retrieval.py`）**：
   - `get_effective_model_config(ModelType.EMBEDDING)` + `with OpenAICompatibleEmbedder(config) as embedder:` 对 `query` 生成向量（捕获配置/Embedding 异常转英文 `error_message`，不透传中文 `safe_message`）。
   - `MemoryChunk.objects.filter(document__status='active', embedding_profile_hash=embedder.profile_hash, version=F('document__active_version'))`，叠加 `apply_visibility_filter` 及可选 `document__scope` / `platform` / `tags`（tags 任一命中：对非空 `tags` 用 `Q` 组合多个 `document__tags__contains=[t]` 取 OR，GIN 索引生效）；`.annotate(distance=CosineDistance('embedding', vector)).order_by('distance', 'document_id', 'chunk_index')[:top_k]`。
   - 返回 `{'status': 'success', 'query': query, 'total': len(items), 'items': [{'memory_id', 'title', 'chunk_index', 'content', 'score'(=round(1-distance, 6)), 'version', 'scope', 'tags', 'platform'}]}`。
6. **`get_memory`（`retrieval.py`）**：按 `id__in` + `status='active'` + `apply_visibility_filter` 一次查询（不循环查库），按请求去重后顺序组装 `items`（含 `id/title/content/tags/platform/scope/version/active_version/vectorization_status/chunk_count/updated_at`），未命中汇总 `missing_ids`。
7. **分层与测试约束**：`services/__init__.py` re-export 公开函数与异常并维护 `__all__`；`unittest.mock.patch` 必须 patch 实际执行子模块路径；写操作不吞 `IntegrityError`；日志用英文且不记录正文/密钥。

## 交付内容与验收标准

- Service 公开入口与 3 组业务函数可被 MCP 薄壳与本地工具无差别调用。
- 覆盖正常/冲突/锁占用/同内容幂等/密钥拒收/参数越界/未找到分支的单元测试（mock Redis 锁、Embedder 与 Celery 投递，不依赖真实外部服务）；返回 dict 形状与 Obsidian 契约一致。
