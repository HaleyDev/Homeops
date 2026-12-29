# 开发计划：共享记忆外部 MCP 工具第一阶段（整篇检索与写入）（已完成归档）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（第一阶段子集，外部 `/mcp/memory` 4 工具） |
| 所属模块 | 共享记忆（`backend/apps/memory/`） |
| 状态 / 优先级 | 已完成 / P1（2026-12-29 验收通过并归档） |
| 里程碑 | M4 平台增强：2026-12-29 ~ 2026-12-31 |
| 涉及范围 | 新增 `services/retrieval.py`、`services/writes.py`、`services/validation.py`、`services/serialization.py`、`mcp/`、`tests/test_mcp_tools.py`、`tests/test_mcp_asgi.py`；微调 `services/documents.py`、`services/exceptions.py`、`services/__init__.py`、`views/base.py` |
| 前置依赖 | `apps.memory` 双表模型、Celery `memory.document.vectorize`（`knowledge` 队列）、Web 独占编辑锁与 `homeops-mcp`（`utils/mcp` Api-Key 鉴权）均已就绪 |

## 关联设计文档

- 主契约（Implemented）：[共享记忆 MCP 第一阶段设计](obsidian://open?vault=notes&file=homeops/shared-memory/memory-mcp-phase-1-design)
- Web 模型与编辑锁契约（Implemented）：[共享记忆 Web 管理与手动向量化设计](obsidian://open?vault=notes&file=homeops/shared-memory/memory-web-management-design)
- 总览计划：[shared-memory-mcp.md](shared-memory-mcp.md)

## 1. 本期交付范围与明确非目标

本期只交付外部 `homeops-mcp` 挂载的 `/mcp/memory`（不带尾斜杠、仅 `Authorization: Api-Key`）4 个工具：

- `search_memory(query=None, tags=None, platform=None, top_k=5, offset=0)`：返回**整篇完整 Markdown 文档**（按文档去重）。
  - 有 `query`（`mode='vector'`）：在线 Embedder 计算 query 向量后，先按 `tags`（OR）/`platform` 过滤生效分块，再按 `document_id` 聚合 `MIN(CosineDistance)` 排序取 Top-N 篇文档，返回 `score`。
  - 无 `query`（`mode='filter'`）：按 `tags`（OR）和/或 `platform` 精确过滤主表直接返回整篇；三者全空报英文参数错误。
- `get_memory(ids)`：按请求 `ids` 顺序批量返回整篇与 `missing_ids`（1~50 个）。
- `create_memory(title, content, tags=None, platform=None)`：`owner_user` 取 Api-Key 绑定用户，落库后自动投递 Celery `knowledge` 队列向量化；投递失败仍如实返回已创建 `item` 与最新 `vectorization_status`/`error_message`。
- `update_memory(id, title=None, content=None, tags=None, platform=None)`：仅本人或超管可改；避让网页 Redis 独占编辑锁（被锁返回 `status='locked'`、`code='memory_edit_lock_conflict'`）、`processing` 禁改；仅改正文递增 `version` 并自动重新向量化（元数据变更且已 `ready` 时不重复向量化）。

**明确不做（留后续阶段）**：`build_memory_tools(user)` 本地工具挂载进 `homeops_assistant`、`delete_memory` MCP 工具、密钥正则拦截、`base_version` 乐观锁（明确不做）、`MCPDomainExposure` 勾选白名单过滤。

## 2. 交付与验收结果（已归档）

- **单元与协议测试**：`docker compose -f docker-compose.dev.yml exec -T backend python manage.py test apps.memory` → **32 tests OK**（含真实 pgvector 分组聚合、`top_k` 计文档数、先过滤再 Top-K、权限/锁/版本/自动投递与 ASGI `structuredContent`、401 场景）。
- **迁移检查**：`makemigrations memory --check --dry-run` → `No changes detected`（未新建迁移、未执行 `migrate`、未改 Compose、未重建镜像，仅重启 `homeops-mcp` 容器加载新域）。
- **真实协议 E2E（23 项断言全过）**：对 `http://127.0.0.1:8011/mcp/memory` 用真实 Api-Key + 真实 Embedding + Celery Worker 完成创建自动向量化到 `ready` → 两种检索用法与过滤 → 跨用户拒绝与 Web 锁互斥 → 正文更新版本递增、自动重向量化并语义命中新内容。临时文档、Api-Key、用户与 Redis 锁键已全部清理。
- **MCP Hub 目录**：`list_registered_mcp_domains()` 已返回 `memory` 域与 4 个工具元数据，前端 MCP 管理页自动可见。
- **文档同步**：Obsidian `memory-mcp-phase-1-design.md` 更新为 `Implemented` 并回填验收结果，同步 `homeops/README.md`、`共享记忆方案索引.md` 与旧数据模型契约说明；`dev_plane` 台账同步更新。

## 3. 后续待办（回到父计划 `shared-memory-mcp.md` 跟踪）

1. 内置助手本地方法工具 `memory/tools.py` `build_memory_tools(user)`（直接复用本期 `services` 包公开函数）。
2. `delete_memory` MCP 工具是否开放（需先与用户确认，本期按约定未提供）。
3. 密钥正则拦截（`MEMORY_SECRET_GUARD_ENABLED`）是否启用。
