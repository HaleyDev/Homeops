# 开发计划：共享记忆 Web 管理与手动向量化（`memory-web-management`）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `memory-web-management` |
| 所属模块 | 共享记忆（`backend/apps/memory`、`frontend/web/src/views/memory/`、`api/memory/`） |
| 状态 / 优先级 | 已完成 / P1 |
| 里程碑 | M4 平台增强：2026-12-29 ~ 2026-12-31 |
| 涉及范围 | `/api/memories/` REST、手动向量化 Celery 任务与 `pending` 状态、Agent Center 下共享记忆页面与双语 i18n；后续再做 MCP |
| 前置依赖 | 双表模型与 `makemigrations` 迁移文件（已完成）；`knowledge` `split_text` / `OpenAICompatibleEmbedder`；dev 库执行 `migrate memory`（待用户明确命令） |

## 关联设计文档

- 主契约：[共享记忆 Web 管理与手动向量化设计](obsidian://open?vault=notes&file=homeops/shared-memory/memory-web-management-design)
- 代码参考：`backend/apps/knowledge/views/knowledge_base.py`、`services/vectorization.py`、`tasks.py`；`frontend/web/src/views/system-setting/knowledge-base.vue`

## 1. 现在要做什么

按用户要求**先做网页管理与手动向量化闭环，确认没问题后再做 MCP**（本 Feature 提前于 `shared-memory-mcp` 的 MCP 子项执行，并推翻早期「不做 `/api/memories/` 业务 REST」的非目标）。

- 本期做：列表/筛选/分页、详情、新建、编辑、删除；手动点击触发 Celery 向量化（新建/编辑不自动投递）；`vectorization_status` 增加 `pending` 默认态；本人或超管可改/删/向量化，登录用户可读。
- 并发编辑保护（追加需求，已交付）：采用 **Redis 独占会话编辑锁**（`memory:edit:doc:{id}`，TTL 60s + 前端 20s 心跳续期，保存/取消主动释放，超时被动过期）；`PATCH` 强制携带 `lock_token`；`is_editing` 时其他用户仅可查看，编辑/删除/向量化互斥，`processing` 状态禁止进入编辑。
- 本期不做：`/mcp/memory` MCP 子应用、`build_memory_tools`、密钥正则、`base_version` 乐观锁（由独占编辑锁替代）、scope 权限强制隔离、向量检索接口、历史快照表。

## 2. 交付清单（实现情况）

- **后端**：`models.py` 增加 `VectorizationStatus.PENDING` 并默认 `pending`（未落库 `0001_initial.py` 已由命令重新生成）；`settings.py` 增加 `MEMORY_*` 配置与 `memory.document.vectorize` 路由到 `knowledge` 队列；`services/documents.py`（CRUD 事务、正文变更才增 `version`）、`services/vectorization.py`（手动投递、幂等领取、原子替换分块、失败保留旧分块、英文错误映射）、`tasks.py`、`serializers/memory.py`（英文校验）、`views/memory.py` + `urls.py` 挂到 `/api/memories/`；11 个单测通过。
- **前端**：`api/memory/index.ts`；路由 `SharedMemory`（`/agent-center/memory`，icon `lucide:brain`，登录即可见）；`views/memory/index.vue`（筛选、远程分页 `NDataTable`、`processing` 时 3s 轮询并防竞态）、`components/memory-form-modal.vue`（标题/平台/自由标签 NSelect/正文）、`components/memory-detail-drawer.vue`（详情、失败提示、纯文本正文预览）；`zh-CN`/`en-US` `page.json` 新增 `memory` 节点；`vue-tsc` 与 Vitest 通过。

## 3. 完成要点与归档说明（2026-12-29 已验收）

- **迁移与运行**：经用户明确同意后已在开发库执行 `python manage.py migrate memory`（仅建共享记忆两表，`mcp_gateway` 迁移未执行）；已重启 dev `celery-worker` 并确认注册 `memory.document.vectorize`（消费 `knowledge` 队列）。
- **联调中修复的问题**：
  - `tasks.py` 的 `vectorize_memory_document` 补上 `bind=True`（否则 `apply_async` 报 `missing 'self'` 导致投递 503），新增通过 `vectorize_memory_document.apply(...)` 真实走 Celery 参数绑定的回归测试，共 12 个后端单测通过。
  - 修复表格筛选框被 Naive UI 默认 `width: 100%` 撑满竖排、固定列被弹性 `minWidth` 挤压重叠的问题（筛选框显式宽度 + 单列弹性列宽 + `scroll-x`），修正投递成功提示文案语病。
- **浏览器端到端验收（Playwright 驱动本机 Chrome 访问 Vite 5888）**：
  - 真实 UI 登录 → 侧边栏「共享记忆」菜单可见；空列表与新建表单必填校验正常。
  - 新建记忆为 `pending`（待向量化），等待 3.5s 确认**不自动向量化**；点击「向量化」→ `processing` → 真实调用已配置的 Embedding 模型后变为 `ready`（`active_version=v1`、`chunk_count>=1`）。
  - 只改标题不增版本、状态保持 `ready`；改正文后 `version` 变为 `v2`、状态变 `pending` 且旧分块保留（`active_version` 仍为 1）；再点「重新向量化」后原子切换为 `active_version=2` 并替换新分块。
  - 标签、平台、关键词筛选与详情抽屉（纯文本正文、失败提示）均正常；非本人且非超管看到编辑/向量化/删除按钮禁用，直接调 `PATCH` 接口返回 403；删除确认后文档与分块级联清理，浏览器控制台 0 报错。
  - 验收后测试文档、分块与临时测试账号已全部清理；`vue-tsc`、Vitest 与前端生产构建通过。
- **台账同步**：Obsidian `memory-web-management-design` 状态更新为 `Implemented`；`features.json` 本 Feature 与子项改为 `done`，并从 `plans/README.md` 待办表移除。
- **追加：Redis 独占编辑锁（2026-12-29 完成并验收）**：
  - 新增 `services/edit_lock.py`（独立 Redis DB `/2`，`SET NX EX` 加锁 + Lua 校验 token 续期/释放；写路径 Redis 故障 fail-closed 返回 503，列表锁展示降级为不显示锁）；新增 `POST /edit-lock/`、`/edit-lock/renew/`、`/edit-lock/release/` 接口；`PATCH` 强制 `lock_token` 且事务提交后释放锁；`processing` 禁止获取/保存锁；`DELETE`、`vectorize` 遇到编辑锁返回 409。无数据库 schema 变更、未执行迁移。
  - 前端列表与详情抽屉展示「编辑中」标识并禁用编辑/向量化/删除，进入编辑先抢锁、每 20s 续期，保存/取消/关闭/路由失活/卸载主动释放；续期失败或保存 409 时弹窗保留草稿并显示锁失效警告、禁用保存。中英文 i18n 已补齐。
  - 验证：`manage.py test apps.memory` 19 个单测通过（新增 7 个锁专项测试）；`vue-tsc`、Vitest、前端生产构建通过；双超管账号真实浏览器 + Redis DB `/2` E2E 16 项断言全部通过，临时账号与测试数据已清理。
- **后续衔接**：按用户拍板，MCP（`/mcp/memory`）与内置助手本地工具（`build_memory_tools`）待用户看过页面确认无误后再启动（`shared-memory-mcp` 相关子项仍为 `todo`）。
