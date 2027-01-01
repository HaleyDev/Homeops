# 开发计划：共享记忆服务（MCP + 本地工具）（`shared-memory-mcp`）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（模块 `memory`，下分 6 个子项计划） |
| 所属模块 | 共享记忆（新增 `backend/apps/memory`，联动 `ai_assistant`、复用 `mcp_gateway` / `utils/mcp` / `accounts` / `knowledge`） |
| 状态 / 优先级 | 进行中 / P1（第一阶段外部 `/mcp/memory` 4 工具、Web 管理与手动向量化已验收完成；内置助手本地工具与写安全补充等留后续阶段） |
| 里程碑 | M4 平台增强：2026-12-27 ~ 2026-12-31 |
| 涉及范围 | 新增 `backend/apps/memory/`；修改 `backend/backend/settings.py`；在 `ai_assistant/services/chat.py` 与 `agent/agent.py` 挂载本地工具与提示词；测试与 Obsidian 文档同步 |
| 前置依赖 | `homeops-mcp` 容器、`mcp_asgi.py`、`utils/mcp` 注册与鉴权、`MCP Hub` 前端页、`UserApiKey` 共用校验函数均已落地；`knowledge` 的 `split_text` / `OpenAICompatibleEmbedder` 可复用；Embedding 模型需在 `system_setting` 配好 |

## 关联设计文档

- 方案总索引：[共享记忆方案索引](obsidian://open?vault=notes&file=homeops/shared-memory/%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%E6%96%B9%E6%A1%88%E7%B4%A2%E5%BC%95)
- 总体流程与边界：[HomeOps 共享记忆 - 总体方案](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%80%BB%E4%BD%93%E6%96%B9%E6%A1%88)
- 双表字段与 3 个工具契约（重点）：[HomeOps 共享记忆 - 数据模型与接口设计](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%95%B0%E6%8D%AE%E6%A8%A1%E5%9E%8B%E4%B8%8E%E6%8E%A5%E5%8F%A3%E8%AE%BE%E8%AE%A1)
- Api-Key 鉴权、密钥正则与本地工具（重点第 1、2、5 节）：[HomeOps 共享记忆 - 权限治理与技术调研](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%9D%83%E9%99%90%E6%B2%BB%E7%90%86%E4%B8%8E%E6%8A%80%E6%9C%AF%E8%B0%83%E7%A0%94)

> 设计稿部分段落落后于当前代码（Obsidian 2026-12-26 两期收敛稿之后又发生了目录迁移与 MCP Hub 调整）。**执行时按「AGENTS.md + 当前代码现状」对齐以下口径**，落地验收后再回填 Obsidian：
> 1. App 位置：按 `AGENTS.md` 第 1.3 节建在 **`backend/apps/memory/`**（`AppConfig.name = 'apps.memory'`、label 为 `memory`、导入写 `from apps.memory...`），不是设计稿里的 `backend/memory/`。
> 2. MCP SDK 与依赖：容器内与 `requirements.txt` 已是 **`mcp==2.4.1`**（不是 2.3.0），无需改 `requirements.txt`、无需重建镜像。
> 3. 网关与容器：`homeops-mcp`（`8011`）、`backend/mcp_asgi.py`、`utils/mcp`（Api-Key 中间件、ContextVar、域自动发现与 `/mcp/<domain>` 挂载、合并 lifespan）**均已实现并在 dev 运行**；本期不再改 Compose、不新建容器，也不改 `utils/mcp`。
> 4. 工具暴露规则：当前代码已明确改为**「注册即暴露全部候选工具，凡持有效 HomeOps Api-Key 的外部调用方均可调用」**（见 `mcp_gateway/tests.py` 中断言 `PATCH .../exposure/` 返回 404、`tests_asgi.py` 中断言全工具开放）。本期**不实现** `MCPDomainExposure` 勾选/启停拦截、不补 exposure 写接口，也不动 `mcp_gateway.0001_initial` 这张当前未被代码使用、且开发库尚未迁移的表。
> 5. 前端：MCP 管理页已在 `frontend/web/src/views/agent-center/mcp/`（超管可见），负责域目录、方法详情与客户端 `mcpServers` 配置生成。`memory` 域注册后会自动出现在 `GET /api/mcp-gateway/domains/` 和该页面，**无需新建 `system-setting/mcp-gateway.vue` 页面**。
> 6. 内置助手：共享记忆采用独立子 Agent `memory_assistant`（在 `agent.py` 直接 `sub_agents` 挂载），本地工具通过 ADK `ToolContext.user_id` 绑定当前用户，**不改 `chat.py`、不走 ADK `McpToolset` HTTP 自连**。
> 7. `accounts` 已抽取 `apps.accounts.services.authenticate_user_api_key` 并接入 `ApiKeyAuthMiddleware`，本期直接复用、不改 `accounts`。
> 8. 归属字段（2026-12-29 用户确认）：只保留 `owner_user` 外键，**不设 `owner_agent_id` 字段与 `agent_id` 入参**（当前无 Agent 表，避免无约束字符串和模型乱传入参）。

## 0. 进度快照（2026-12-29 更新）

- **已完成并归档**：App 骨架与双表模型（子项 1）、Celery 异步向量化与原子替换（子项 3）、Web REST/手动向量化页面/Redis 独占编辑锁（`memory-web-management`），以及**第一阶段外部 `/mcp/memory` 4 工具**（见 [memory-mcp-tools-phase-1.md](memory-mcp-tools-phase-1.md)，设计契约以 [共享记忆 MCP 第一阶段设计](obsidian://open?vault=notes&file=homeops/shared-memory/memory-mcp-phase-1-design) 为准）。
- **契约修正**：MCP 检索直接返回**去重整篇文档**（支持 `query` 向量 + `tags` OR/`platform` 过滤，或无 `query` 纯过滤直查），写入拆为 `create_memory` / `update_memory` 并在 MCP 保存后自动投递向量化。下文旧「3 工具 + 返回片段 + `upsert_memory`」描述仅作历史参考。
- **内置子 Agent 已完成（2026-12-29）**：子项 5 按用户最新要求以独立子 Agent `memory_assistant` + 本地工具工厂 `build_memory_tools(user)` 落地（见 [memory-assistant-local-tools.md](memory-assistant-local-tools.md) 与 [共享记忆子 Agent 设计](obsidian://open?vault=notes&file=homeops/shared-memory/memory-assistant-subagent-design)）。
- **剩余待办（后续阶段，待用户确认范围后排期）**：密钥正则拦截（子项 2 残余部分）、`delete_memory` MCP 工具及后续整体验收（子项 6 剩余部分）。`base_version` 乐观锁与 `MCPDomainExposure` 勾选拦截已明确不做。

## 1. 现在要做什么

落地第一期共享记忆底座：一篇记忆是一份可持续更新的 Markdown 文档，正文直接存 PostgreSQL，分块向量异步计算并原子切换生效版本；外部 Agent 通过统一 `homeops-mcp` 的 `/mcp/memory`（仅 `Authorization: Api-Key`）调用 3 个工具，内置 `homeops_assistant` 通过本地 Python 闭包直调同一 Service。

- `search_memory(query, top_k=10, tags=None, platform=None, scope=None)`：向量检索 Top-K 片段数组（只返回片段，返回 `memory_id`，支持 `tags` 任一命中与 `platform` 过滤）。
- `get_memory(ids)`：按 id 批量读回主表最新完整正文，附 `tags`、`platform`、`version` / `active_version` / `vectorization_status` 与 `missing_ids`。
- `upsert_memory(..., tags=None, platform=None)`：无 `id` 新建、有 `id` 更新；`tags` 为字符串数组（None 时新建取 `[]`、更新保留原标签）；Redis 写锁 + 可选 `base_version` 乐观锁 + 同内容幂等；保存正文后投递 Celery 异步分块向量化。

> **数据模型定稿（2026-12-29 用户确认）**：保持 **2 张表**（`memory_documents` + `memory_chunks`），不建 `MemoryCategory` 分类表、去掉固定 `memory_type` 枚举，改用主表 `tags` JSONField 字符串数组（配 GIN 索引）；主表另加 `platform` CharField(128, default='')（空串=通用，非空=某台机器标识，不建平台表、不硬编码枚举）。工具仍为 3 个。

**明确不做（非目标）**：`/api/memories/` 业务 REST；`append` / `archive` / `revoke` / `list_memory_versions` 工具；历史快照表 `MemoryVersion` 与 `unique_key`；MinIO/本地文件存正文；scope 权限隔离强制开启与 `pending` 审核流（`MEMORY_ENFORCE_SCOPE_PERMISSIONS` 默认 `False`）；`MCPServerConfig`、外部 MCP 添加/转发、`McpToolset` 自连、为助手自动签发 Api-Key；外部 MCP 勾选白名单拦截（见上方第 4 点现状说明）；前端新页面。

## 2. 子项拆解（执行顺序）

| 子项 | 子计划文档 | 核心产出 | 依赖 |
| --- | --- | --- | --- |
| 1 | [memory-model-setup.md](memory-model-setup.md) | `apps.memory` 骨架、`MEMORY_*` settings、双表 Model、`makemigrations` 生成迁移（不执行 `migrate`） | 无 |
| 2 | [memory-core-services.md](memory-core-services.md) | **进行中**：校验、整篇 `search`/`get`、Agent `create`/`update` Service 已实现；**剩余**：密钥正则拦截（`base_version` 已明确不做） | 子项 1 |
| 3 | [memory-vectorization-task.md](memory-vectorization-task.md) | **已完成**：`services/vectorization.py`、`tasks.py`（`memory.document.vectorize` → `knowledge` 队列）原子替换分块 | 子项 1 |
| 4 | [memory-mcp-domain.md](memory-mcp-domain.md)（第一阶段详见 [memory-mcp-tools-phase-1.md](memory-mcp-tools-phase-1.md)） | **已完成第一阶段**：`memory/mcp/` 独立 `MCPServer` 4 工具薄壳（`search_memory`/`get_memory`/`create_memory`/`update_memory`）+ 注册 `MCPDomainDescriptor`，接入 `/mcp/memory` | 子项 2、3 |
| 5 | [memory-assistant-local-tools.md](memory-assistant-local-tools.md) | **已完成**：`memory/tools.py` 4 个本地工具（`ToolContext.user_id` 绑定用户）+ 独立子 Agent `memory_assistant` 在 `agent.py` 直接挂载（`chat.py` 零改动） | 子项 2、3 |
| 6 | [memory-tests-acceptance.md](memory-tests-acceptance.md) | **进行中**：第一阶段单测/ASGI/HTTP E2E 与本地子 Agent 单测/对话 E2E 已完成；**剩余**：密钥正则测试与后续阶段整体验收（含 `delete_memory` 待确认） | 子项 1~5 |

## 3. 交付内容与验收标准

- 交付 `backend/apps/memory/` 标准分层目录（`services/`、`views/`、`serializers/` 按需留包或不建空壳、`mcp/`、`tasks.py`、`tools.py`、`permissions.py`、`tests/`），迁移文件由容器内 `makemigrations memory` 生成。
- 数据库迁移红线：**未经用户明确命令绝不执行 `migrate`**（包括生产 Compose 重启 `backend` 触发默认 CMD 迁移）；`memory_chunks` 无 HNSW 索引。
- `docker compose -f docker-compose.dev.yml exec backend python manage.py check` 通过；`apps.memory` 与相关回归测试通过。
- 外部调用 `/mcp/memory`（不带尾斜杠、无 307）经有效 Api-Key 可完成 initialize / `tools/list` / 3 个工具调用；无 Key / Bearer / 无效 Key 均 401。
- 异步向量化完成后 `active_version == version`、`vectorization_status='ready'`；版本乱序丢弃，失败只标 `failed` 且保留旧分块与 `active_version`。
- 内置助手通过本地闭包直调 Service（停掉 `homeops-mcp` 容器也可用），闭包签名不含 `user`/`user_id`，落库 `owner_user` 为当前聊天用户。
- 所有业务异常消息、`code`、落库 `error_message` 与日志消息均为英文（注意 `knowledge` 既有 `safe_message` 是中文，需在 memory 边界映射为英文固定文案，不直接透传）。
- 完成后同步：Obsidian 共享记忆 4 篇状态改为 `Implemented` 并回填上述实现偏差、`features.json` 子项与 Feature 改为 `done`、从 `plans/README.md` 待办表移除。
