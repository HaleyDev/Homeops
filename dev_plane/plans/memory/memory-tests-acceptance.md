# 开发计划：端到端测试、文档同步与验收（`shared-memory-mcp` / 子项 6）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（子 Feature：测试与收尾验收） |
| 所属模块 | 共享记忆（`backend/apps/memory/tests/`）+ `accounts` / `ai_assistant` / `mcp_gateway` / `knowledge` 回归与文档台账同步 |
| 状态 / 优先级 | 进行中 / P1（第一阶段 Service 单测、ASGI 协议测试、真实 HTTP JSON-RPC E2E 与内置本地工具/子 Agent 单测 `tests/test_tools.py` 均已完成；剩余密钥正则测试、`delete_memory` 待确认项与整体验收） |
| 里程碑 | M4 平台增强：2026-12-27 ~ 2026-12-31 |
| 涉及范围 | 模型/约束、Service 并发与幂等、Celery 原子替换、MCP ASGI 传输、本地工具挂载测试；`manage.py check`；三边文档/台账同步 |
| 前置依赖 | 子项 1~5 代码完成 |

## 关联设计文档

- [权限治理与技术调研 8.2 节](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%9D%83%E9%99%90%E6%B2%BB%E7%90%86%E4%B8%8E%E6%8A%80%E6%9C%AF%E8%B0%83%E7%A0%94)（验收清单；按当前「注册即开放」与本地工具现状裁剪）
- 代码参考：`backend/apps/mcp_gateway/tests_asgi.py`（`httpx.ASGITransport` + `AsyncExitStack` 进子应用 lifespan）、`backend/apps/knowledge/tests/test_mcp_server.py`

## 现在要做什么

补齐共享记忆全链路自动化测试与回归，确认安全红线零违反，并在功能验收通过后完成 Obsidian、`features.json`、`dev_plane` 三边状态同步。

明确不做：不在测试中连接外部真实 LLM/Embedding/Redis Broker（mock 掉）；不擅自执行开发库/生产库 `migrate`；不在测试中绕过 Django 测试库保护去 flush 非测试库。

## 需要做哪些东西

1. **运行前安全检查**：先确认开发容器 `DATABASES['default']` 指向 compose 内 `db`（本地开发库），再让 Django 自动创建/销毁独立临时测试库（`test_*`）。优先在 `backend` 容器内执行测试：
   ```bash
   docker compose -f docker-compose.dev.yml exec backend python manage.py check
   docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations --check --dry-run
   docker compose -f docker-compose.dev.yml exec backend python manage.py test apps.memory apps.ai_assistant apps.mcp_gateway apps.accounts apps.knowledge.tests.test_mcp_server apps.knowledge.tests.test_vectorization
   ```
2. **模型与迁移检查**：表名 `memory_documents`/`memory_chunks`、唯一约束 `(document, chunk_index)`、CheckConstraint、无 HNSW、无 `unique_key`、无历史快照表；迁移文件由 `makemigrations` 生成。
3. **Service 与并发测试**（`tests/` 按 `test_models.py` / `test_services.py` / `test_vectorization.py` 拆分）：
   - `upsert` 新建/更新/同内容幂等（`unchanged=True` 不增 version）/`failed` 状态同内容重投不增 version；`on_commit` 在 `TestCase` 中显式 mock/capture 验证投递参数 `(document_id, target_version)`。
   - `base_version` 过期返回 `conflict` 和最新全文且不写入；Redis 锁超时返回 `locked`；不存在 id 返回 `memory_not_found`。
   - 密钥正则 5 类样例命中返回 `memory_secret_detected` 且响应与日志均不含命中串；正常 Markdown 命令示例不误伤。
   - `search_memory` 过滤 `status='active'`、`embedding_profile_hash`、`version=F('document__active_version')` 与可选 `scope`/`platform`/`tags`（GIN contains）；`get_memory` 保持入参顺序并汇总 `missing_ids`。
   - 向量化：原子替换、旧任务晚到丢弃、Embedding/分块失败保留旧分块与 `active_version` 仅标 `failed`、投递失败补偿 `failed`；所有 `error_message` 与异常消息为英文。
4. **MCP ASGI 传输端到端**（参照 `tests_asgi.py`）：
   - 用真实 `memory` `create_streamable_app()` + `build_mcp_root_app({'memory': subapp})`（或含全部已注册域的 `mcp_asgi` 组合）在 `AsyncExitStack` 中进 lifespan；patch `utils.mcp.auth.authenticate_user_api_key` 校验假 Key，patch Service/Embedding 调用。
   - 断言：无头、`Bearer <JWT>`、坏 Key 均 401 且带 `WWW-Authenticate: Api-Key`；裸路径 `/mcp/memory`（不带尾斜杠）initialize 返回 200 而非 307；`tools/list` 恰好返回 3 个工具且 schema 不含 `user`/`user_id`；`tools/call` 走通 `search` → `upsert` → `get`（Service 可用真实库逻辑、mock Embedding/锁/投递）；并发两个不同 `ctx.user` 请求写入不串 `owner_user`；`AsyncExitStack` 退出无 task group 报错。
5. **本地助手工具与前端/网关回归**：
   - 验证 `build_memory_tools` 闭包直调 Service、开关关闭不挂载、`owner_user` 归属当前用户、无 `McpToolset` 网络自连。
   - 验证 `GET /api/mcp-gateway/domains/` 含 `memory`（普通用户仍 403，超管 200），既有 `mcp_gateway` 测试（含 exposure 写接口 404）不被破坏；前端无需改代码时跑 `pnpm -F @vben/web typecheck` 确认无回归即可。
6. **可选容器级冒烟（开发环境）**：代码完成后 `docker compose -f docker-compose.dev.yml restart homeops-mcp`（uvicorn 纯启动、无 migrate）并用真实 Api-Key 请求 `http://localhost:8011/mcp/memory` 做 `initialize` + `tools/list` 验证。**落库表结构需先由用户明确下令执行 `python manage.py migrate memory`**（当前 `mcp_gateway.0001_initial` 未应用不影响本功能，但不要让盲目全量 `migrate` 绕过确认）。
7. **三边同步（验收通过后）**：
   - Obsidian 4 篇共享记忆文档状态改为 `Implemented`（或注明部分实现），回填实现偏差：`apps.memory` 路径、`mcp==2.4.1`、前端位于 `agent-center/mcp`、当前「注册即对有效 Api-Key 开放全部工具」、`MCPDomainExposure` 表/白名单未接入运行时、`build_memory_tools` 用 `sync_to_async` 接入 `_build_local_mcp_tools`，并用 `if_match` 编辑。
   - `dev_plane/overview/features.json`：6 个 `subFeatures` 与 `shared-memory-mcp` 改为 `done`、更新 `updatedAt`（注意 `python3 -m json.tool` 校验）。
   - `dev_plane/plans/README.md`：从「当前待办索引」移除共享记忆 7 行（总览 + 6 子项），本系列计划文档标注完成要点与归档。

## 交付内容与验收标准

- 上述测试命令与 `manage.py check` 全绿；无未授权 `migrate`、无手写迁移文件、无新增镜像构建。
- 外部 MCP 与内部本地工具两大闭环测试全部通过，Obsidian / `features.json` / `plans/README.md` 状态一致。
