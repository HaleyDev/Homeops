# AGENTS.md — HomeOps Agent 开发与协作规范

本文件适用于在 HomeOps 仓库中工作的所有 AI Coding Agent。与代码冲突时以代码现状和用户当次明确要求为准。

## 1. 项目概览与目录结构

HomeOps 是面向内网环境的运维工具集成平台，正在向多 Agent 协作与任务执行平台演进。

- **后端**：Django 6.x + Django REST Framework + Celery + Google ADK / Claude Agent SDK，代码在 `backend/`。**所有业务 Django App 统一放在 `backend/apps/` 下**（`accounts`、`ai_assistant`、`ai_review`、`knowledge`、`skill_hub`、`system_setting`、`logcenter`）；项目配置包在 `backend/backend/`（settings/urls/celery/wsgi），公共非模型组件在 `backend/utils/`。
- **前端**：Vue 3 + TypeScript + Vben Admin 5.x（pnpm monorepo）+ Naive UI，主应用在 `frontend/web/`，共享包在 `frontend/packages/`。
- **数据与中间件**：PostgreSQL（pgvector）+ Redis；文件产物使用本地存储或 MinIO。
- **部署**：Docker Compose（`docker-compose.dev.yml` / `docker-compose.yml`）+ 根目录 `Makefile` + GitLab CI。

```text
backend/                  Django 后端
├── apps/                 所有业务 Django App 的唯一存放目录（apps/<app_name>/）
├── backend/              项目配置包（settings.py、urls.py、celery.py、wsgi.py、api.py 等）
├── utils/                公共基础设施封装（无业务表、无业务模型）
├── manage.py
└── uwsgi.ini
frontend/                 Vben Admin 前端 monorepo
docker/                   Dockerfile、数据库/知识库初始化与挂载数据目录
dev_plane/                开发计划与迭代看板（overview/features.json、index.html 与 plans/<模块>/<feature>.md）
```

> **重要变更**：仓库内的 `docs/` 目录已永久移除，设计文档不再存放在代码仓库中。

### 1.1 三份信息源的边界：未来设计 vs 当前现状 vs 执行进度

在使用 Obsidian、`dev_plane` 和 Qoder RepoWiki（`.qoder/repowiki/`）之前，必须先分清它们各自的时间维度与用途，**三者互补、不可互相替代**：

| 信息源 | 所在位置 | 时间维度与性质 | 回答的核心问题 | 事实依据与可靠性规则 |
|---|---|---|---|---|
| **Obsidian 设计文档** | Obsidian vault `notes` → `homeops/` | **面向未来**：设计方案、技术选型、表/接口契约、演进规划。允许大量内容尚未实现（`Draft` / 规划稿），先把方案写在这里作为目标蓝图；已落地的部分标注 `Implemented` | 「我们**打算把系统做成什么样**？目标契约是什么？」 | 以**用户确认的设计结论**和文档自身声明为准。设计写了 ≠ 代码已实现；实现完成后要把最终落地形态回填到这里 |
| **Qoder RepoWiki** | 代码仓库 `.qoder/repowiki/`（由代码扫描生成的知识卡片） | **描述现在**：当前代码库里已经存在的模块、调用链、配置与工程模式快照 | 「**当前代码**已经实现了什么、怎么组织的？」 | 是**当前代码现状的索引与摘要**，非设计契约，也不包含尚未编码的规划。可能滞后于最新代码；冲突时一律以仓库实际代码为准。**不要手工编辑生成卡片，也不要把未实现的方案写进 RepoWiki** |
| **`dev_plane` 开发计划与看板** | 代码仓库 `dev_plane/`（`features.json` + `plans/*.md`） | **面向当下推进**：现在已经做完的、正在做的、接下来规划排期要做的事情与里程碑状态 | 「**现在推进到哪一步**？还有哪些 Feature/子任务待做？谁优先做？」 | 以 `overview/features.json` 与代码实际交付进度共同核对为准；任务详情引用 Obsidian 设计，进度状态记录实际执行结果 |

**典型协作场景（不要混淆三者的角色）**：

- **开始实现一个功能前**：
  1. 查 `dev_plane`（`features.json` / `plans/`）确认这个功能**是否在做、优先级与排期、已完成哪些子项**；
  2. 查 **Obsidian** 拿到**目标设计方案与接口/表契约**（即使其中某项还是 Draft 未实现，它就是我们要落地的目标，但要识别并解决文内「待确认」项）；
  3. 读 **实际代码**（可先借助 **RepoWiki** 快速定位现有模块和调用关系，再核对源码）了解**当前已实现的基础**，判断设计与现状的差距。
- **判断某个能力「有没有实现」**：**只看代码和 `dev_plane` 完成状态**，绝不因为 Obsidian 里有一篇完整设计文档就认定代码已经实现。
- **判断某个功能「应该怎么做、做成什么样」**：**以 Obsidian 设计文档为准**（如与现状冲突，看设计文档是否说明了演进/变更计划），不要因为 RepoWiki 或当前代码里还没写、或写法不同，就否定 Obsidian 里的目标方案。
- **功能落地后的三边同步**：
  1. **代码**实现落地（通过测试与检查）；
  2. **Obsidian** 把设计文档状态更新为 `Implemented`（或注明部分实现），回填最终实现偏差，使其继续代表准确的目标契约；
  3. **`dev_plane`** 把对应 Feature / Sub Feature 状态改为 `done` 并归档完成要点。
  RepoWiki 不需要也不应该手工修改——它会在后续按当前代码重新生成时自然反映新现状。

### 1.2 文档三层分工速记

- **设计文档 / 技术方案 / 未来规划契约** → **Obsidian**（见第 2 节）。
- **开发计划 / Feature 拆解 / 里程碑排期 / 已完成与进行中进度** → 仓库 **`dev_plane/`**（见第 3 节），只拆解执行、引用设计，不重复粘贴设计全文。
- **当前代码现状说明** → 以代码本身为准（可读 RepoWiki 辅助定位，或就近看代码注释 / 根 `README.md` 简短用法）。

### 1.3 后端 App 与分层目录格式（新增 App / 新模块必须遵守）

#### 1.3.1 App 归属与命名

- **业务 App 一律建在 `backend/apps/<app_name>/`**（下划线命名，如 `memory`、`mcp_gateway`），禁止再直接建在 `backend/` 一级目录下；项目配置包 `backend/backend/` 和公共封装 `backend/utils/` 不存放业务 App。
- `AppConfig.name` 写完整模块路径 `apps.<app_name>`（默认 `label` 仍为 `<app_name>`）；`settings.py` 的 `INSTALLED_APPS` 注册 `'apps.<app_name>'`；Python 导入统一写 `from apps.<app_name>...`。
- 模型外键 / `AUTH_USER_MODEL` 使用 `'app_label.ModelName'`（如 `'accounts.User'`），**不要**写成 `'apps.accounts.User'`。
- 新增 App 骨架用命令生成：`python manage.py startapp <app_name> backend/apps/<app_name>`（目录需先存在），再改 `apps.py` 的 `name` 并注册 `INSTALLED_APPS`。

#### 1.3.2 单个业务 App 内部的标准目录格式

```text
backend/apps/<app_name>/
├── __init__.py
├── apps.py                   # name = 'apps.<app_name>'
├── models.py                 # ORM 模型（表结构变更严格遵守第 4.1 节迁移红线）
├── urls.py                   # 路由聚合：统一 from .views import ... 从包入口导入视图类
├── serializers/              # 序列化器目录包
│   ├── __init__.py           # re-export 公开 Serializer 类（列表写进 __all__）
│   ├── base.py               # 可选：多个子模块共用的校验/基类辅助
│   └── <resource>.py         # 按业务资源拆分子文件（如 api_key.py、provider.py）
├── views/                    # 视图目录包（HTTP 薄壳层）
│   ├── __init__.py           # re-export 公开 View/ViewSet 类
│   ├── base.py               # 可选：共享的 HTTP 辅助函数与 DRF 异常类
│   └── <resource>.py         # 按业务资源拆分子文件（如 auth.py、skills.py）
├── services/                 # 业务服务层目录包（写操作、事务、外部系统编排）
│   ├── __init__.py           # re-export 公开函数/异常/数据类并维护 __all__
│   ├── exceptions.py         # 可选：跨子模块共享的领域异常，避免循环导入
│   └── <domain>.py           # 按业务职责命名（如 model_selection.py、review_comments.py）
├── tasks.py                  # Celery 任务薄壳：只解析参数并调用 services 层
└── tests.py 或 tests/        # 单元测试（大模块建议放 tests/ 目录包）
```

分层职责要求：

- **`services/` 目录包**：多步写操作、状态流转、跨资源一致性、外部 HTTP/LLM/存储调用编排放这里。子模块按业务职责命名，不把所有函数堆进一个巨型文件。`__init__.py` 负责 re-export 公开 API，使**外部调用方统一写 `from apps.<app_name>.services import ...`，不依赖内部子文件路径**。简单 DRF 默认 CRUD / 轻量查询可留在 View/ViewSet。
- **`views/` 目录包**：只做鉴权、参数解析、调用 `services` / 轻量查询、返回响应（沿用 `backend.api` 的 `ApiResponseMixin` 与 `ok()`，协议下载/流式响应除外）。`__init__.py` 统一导出视图类，保证 `urls.py` 的 `from .views import ...` 稳定不变。
- **`serializers/` 目录包**：负责输入校验、字段转换和输出表示，**复杂业务编排下沉到 `services/`**。`__init__.py` 统一导出所有 Serializer 类，保证 `from ..serializers import ...` 稳定不变。
- **禁止跨 App 越界调用**：跨 App 只走对方公开的 `services` 包入口，禁止 import 对方的 `views` / `serializers` 或直接通过 ORM 写对方表。
- **测试 mock 路径**：`unittest.mock.patch` 必须指向**函数实际被执行/查找的子模块路径**（如 `apps.<app>.services.<子模块>.func`、`apps.<app>.views.<子模块>.<helper>`），不要 patch 包 `__init__.py` re-export 出来的转发别名（patch 转发别名不会替换子模块内部引用）。

#### 1.3.3 MCP 相关代码的目录归属

- **对外 MCP 工具壳子**：写在所属业务 App 自己的 `mcp/` 子目录（如 `backend/apps/memory/mcp/server.py`），每个业务域一个独立 `MCPServer` 子应用，薄壳内只取上下文用户并调用本域 `services/`，不与其他业务域混写一个总 `MCPServer`。
- **给系统内置 Agent 的本地 Python 方法工具**：放业务 App 的 `tools.py`（如 `backend/apps/memory/tools.py`），与 `services/` 共用业务函数，不经 HTTP MCP 自连。
- **MCP 暴露/转发配置管理**：放独立的 `apps.mcp_gateway` Django App（管 `services/` 与配置表，不写业务工具）。
- **纯协议公共组件**：放 `backend/utils/mcp/`（鉴权中间件、contextvar、白名单过滤、挂载与 lifespan 组装，无模型）+ 根入口 `backend/mcp_asgi.py`。

## 2. 文档规范（Obsidian）

### 2.1 唯一原则：面向未来的设计文档与方案一律走 Obsidian

1. **查看设计文档**：查阅架构设计、功能设计、接口契约、演进规划、调研方案时，**一律通过 Obsidian 查看**（优先使用 Obsidian MCP 工具），不要去仓库找 `docs/`。同时注意区分：Obsidian 描述的是**目标设计（未来态）**，判断当前实现进度要核对代码、RepoWiki 和 `dev_plane`（见 1.1 节）。
2. **编写文档**：新功能设计、方案评审稿、调研结论、跨模块契约、设计偏差同步，**一律写入 Obsidian vault `notes` 的 `homeops/` 目录**。严禁在代码仓库中重新创建 `docs/` 或把设计正文散落到仓库各处的 Markdown。
3. **开发计划例外但只写拆解**：开发计划、任务拆解和排期写在仓库 `dev_plane/`（规则见第 3 节），其中涉及表结构、API 契约、架构选型、跨模块流程的内容以 Obsidian 设计文档为唯一契约来源，通过链接引用。

### 2.2 Obsidian 位置与分区结构

- **Vault ID**：`notes`
- **Vault 本地绝对路径**：`/Users/hongweihuang/Project/note/Note-repository`
- **HomeOps 文档根目录（vault 相对路径）**：`homeops/`
- **全局总索引（MOC）**：`homeops/README.md`（含完整目录树、Mermaid 关系图、阅读路径与分区导航）

业务与分区对应关系（新建设计文档先选分区，没有合适分区时可新建子目录并在总索引登记）：

| 业务 / 后端 App / 主题 | Obsidian 目录（vault 相对路径） | 代表文档 |
|---|---|---|
| AI 助手、ADK、SSE、MCP/Skill 运行时、对话产物 | `homeops/ai-assistant/` | `adk-sse-chat-current-state`、`ai-assistant-process-trace-design` |
| Skill Hub 包管理与分发 | `homeops/skill-hub/` | `skill-hub-design` |
| 知识库与 RAG | `homeops/knowledge-base/` | `knowledge-base-design`、Phase 1 / Phase 2 |
| GitLab AI 评审、单测生成、GitLabClient、Claude Agent SDK | `homeops/ai-review/` | `gitlab-ai-code-review-design`、`gitlab-common-client-design` |
| 认证登录（OIDC/JWT）、API Key 鉴权 | `homeops/accounts-auth/` | `gitlab-oidc-plan`、`api-key-auth-design` |
| 模型供应商、LLM/Embedding 选择、密钥加密 | `homeops/system-setting/` | `system-setting-llm-config-design` |
| 多 Agent 平台、Task Center、Orchestrator、Worker Runtime | `homeops/multi-agent-platform/` | `00-architecture-overview` … `12-roadmap` |
| 跨 Agent 文档型共享记忆 | `homeops/shared-memory/` | `共享记忆方案索引` 及其子文档 |
| Celery、前端命名等工程规范与指南 | `homeops/engineering-guides/` | `celery-usage-guide`、`frontend-naming-convention` |

### 2.3 Obsidian MCP 使用说明

本机 MCP 服务已在用户级配置 `~/.qoder/settings.json` 的 `mcpServers.obsidian` 中注册：

```json
{
  "command": ".../node",
  "args": [".../obsidian-mcp/dist/main.js", "serve", "--vault", "notes=/Users/hongweihuang/Project/note/Note-repository"]
}
```

- **服务名**：`obsidian`；在 Qoder 中的完整工具名为 `mcp__obsidian__obsidian_<工具名>`（若工具未直接展开在工具列表中，先 `mcp_get` 查参数 schema，再通过 `mcp_call({ toolName: "mcp__obsidian__obsidian_xxx", arguments: {...} })` 调用）。
- **通用参数规则**：
  - `vault` 一律填字符串 **`"notes"`**（必填）。不确定时可先调 `obsidian_list_vaults`。
  - `path` 是**相对于 vault 根目录**的路径，用正斜杠 `/`，必须带 `.md` 后缀（如 `homeops/ai-review/xxx-design.md`）；不要传绝对路径、反斜杠或 `..`。

常用工具与关键参数：

| 工具（省略 `obsidian_` 前缀后的 MCP 名） | 用途 | 关键参数 |
|---|---|---|
| `obsidian_list_vaults` | 列出可用 vault，确认 `notes` 可用 | 无 |
| `obsidian_search_vault` | 按文件名或正文内容搜索笔记 | `vault`、`query`（非空）、`mode`（`"filename"` / `"content"` / `"both"`）、`scope`（建议传 `"homeops"` 限定范围）、`limit` |
| `obsidian_read_note` | 读取笔记分页内容并获取版本 `etag` | `vault`、`path`；长文返回的 `cursor` 可续读；返回的 `etag` 用于安全编辑 |
| `obsidian_create_note` | 新建设计文档（不会覆盖已有文件） | `vault`、`path`、`content`；`create_parents` 默认 `true` 自动建子目录 |
| `obsidian_edit_note` | 追加、前插或整篇替换已有笔记 | `vault`、`path`、`operation`（`"append"` / `"prepend"` / `"replace"`）、`content`；建议传 `if_match`（取自刚读取的 `etag`，防并发覆盖） |
| `obsidian_move_note` | 移动或重命名笔记并自动更新反向链接 | `vault`、`source`、`destination`；`update_links` 默认 `true` |
| `obsidian_create_directory` | 显式创建目录 | `vault`、`path`、`recursive`（默认 `true`） |

**标准操作流程（Agent 读写文档时遵循）**：

- **查看**：先 `obsidian_search_vault`（`scope: "homeops"`，`mode: "both"`）定位笔记 → `obsidian_read_note` 阅读全文（超长时按 `cursor` 继续读）→ 需要确认全局关系时读 `homeops/README.md`。
- **新建设计文档**：确认分区 → `obsidian_create_note`（`path: "homeops/<分区>/<kebab-case-name>.md"`）→ 用 `obsidian_edit_note`（`operation: "append"`）或编辑 `homeops/README.md` 把新文档登记进总索引对应分区表格/列表。
- **更新已有文档**：先 `obsidian_read_note` 拿到最新内容与 `etag` → `obsidian_edit_note` 携带 `if_match` 更新；若返回版本冲突，重新读取后再改。整篇替换时只改需要改的部分，不要丢失原有的 `所属索引` 行。
- **移动/改名**：必须用 `obsidian_move_note`（不要直接删了重建），让它自动更新 vault 内的反向链接，并同步更新 `homeops/README.md` 和仓库 `dev_plane/plans/` 中的 `obsidian://` 链接。
- **MCP 不可用时的兜底**：若当前运行环境没有挂载 `obsidian` MCP，可直接读写本机目录 `/Users/hongweihuang/Project/note/Note-repository/homeops/...`（底层是同一批 Markdown 文件，Obsidian 会自动索引）；仍需遵守下方的链接与索引约定。若既无 MCP 又不在本机文件系统上，先告知用户，不要退回在代码仓库建 `docs/`。

### 2.4 Obsidian 内的写作与链接格式

1. **文件名**：使用短横线命名，如 `example-feature-design.md`；多阶段方案用 `xxx-phase-1.md`、`xxx-phase-2.md`；多 Agent 平台延续 `00-` ~ `12-` 数字前缀风格。**避免在 `homeops/` 下再建名为 `README.md` 的文件**（分区索引起中文/主题名，如 `多 Agent 平台方案索引.md`）。
2. **头部信息**：开头用表格或引用块写明 `状态`（`Draft` / `Confirmed` / `Implemented`）、`所属 App` / `涉及范围`、适用依赖版本（如 `google-adk==2.11.0`）；第二行写 `> 所属索引：[[homeops/README|HomeOps 文档总索引]]`（分区文档可同时注明分区索引）。实现落地后及时把状态更新为 `Implemented` 并同步偏差。
3. **文档互链**：使用完整 vault 路径的 Obsidian wikilink，如 `[[homeops/system-setting/system-setting-llm-config-design|system_setting 与大模型配置设计]]`，不要用 `./xxx.md` 或 `../other-dir/xxx.md` 相对链接（迁移后失效或解析歧义）。
4. **引用仓库源码**：使用本机绝对路径的 `file://` 链接（可附行号说明在显示文本里），例如：
   `[agent.py](file:///Users/hongweihuang/Project/github/Homeops/backend/ai_assistant/agent/agent.py)`。不要在 Obsidian 文档里写 `../backend/...`（离开仓库目录后无法解析）。
5. **安全**：文档中不得写入真实 API Key、Token、密码或生产连接串，示例统一用脱敏占位值。
6. **仓库计划关联 Obsidian**：`dev_plane/plans/*.md` 中引用设计文档使用 Obsidian URI（格式见第 3.3 节）。

## 3. 开发计划规范（`dev_plane/`）

所有**开发计划、Feature 任务拆解、里程碑排期与进度状态（正在做的、待排期做的、已经做完的）**统一维护在仓库 `dev_plane/` 中，不写进 Obsidian，也不散落到其他目录。它是连接「Obsidian 未来设计蓝图」与「代码当前实现现状」的执行台账：一份计划对应把某个目标设计推进落地的具体排期和执行步骤（对应关系见 1.1 节）。

### 3.1 目录与职责（三处联动）

```text
dev_plane/
├── overview/
│   ├── features.json     # 全量 Feature 台账的唯一事实来源（模块 → Feature → Sub Feature 三级）
│   └── index.html        # 树形看板页面（fetch ./features.json 渲染，通常无需手改）
└── plans/
    ├── README.md         # 当前待办索引（仅列未完成 Feature）+ 编写约定
    └── <模块>/<feature>.md   # 每个子 Feature 一份可执行计划 Markdown
```

现有 `plans/` 模块目录：`accounts/`、`ai-assistant/`、`ai-review/`、`knowledge/`、`skill-hub/`、`system-setting/`、`logcenter/`、`infra/`。新模块按此风格新增短横线或模块名子目录，并与 `features.json` 中 `module.id` 对应。

### 3.2 新增或调整开发计划的步骤

1. **先确认设计契约在 Obsidian**：动手拆解前，若功能涉及新表、新接口或跨模块流程，先在 Obsidian 完成或对齐设计文档（见第 2 节）。计划中需要「设计稿但还没写」时，明确写出「实施前先在 Obsidian `homeops/` 补充方案」的前置项，不在计划里临时编契约。
2. **先改 `overview/features.json`**：
   - 在对应 `module.features` 中新增或更新 Feature，字段为：`id`（如 `accounts-rbac`）、`name`、`status`（`done` / `in_progress` / `todo` / `blocked`）、`priority`（`P0` / `P1` / `P2`）、`subFeatures`（`{name, status}` 数组）、`plan`（`{milestone, start, end, owner}`，日期用 `YYYY-MM-DD`）。
   - 同步更新顶层 `updatedAt` 为当天日期；改完用 `python3 -m json.tool dev_plane/overview/features.json > /dev/null` 校验 JSON 合法。
3. **编写 `plans/<模块>/<feature>.md` 执行计划**：文件名用短横线命名（如 `api-key-management-api.md`）。沿用现有计划模板，包含头部元信息表与以下核心内容：
   - **头部表格**：所属模块、状态 / 优先级（与 `features.json` 一致）、里程碑、涉及范围、前置依赖。
   - **关联设计文档**：用 Obsidian URI 链接到 Obsidian 设计稿，可注明重点章节。
   - **1. 现在要做什么**：本期落地范围与明确不做什么（非目标）。
   - **2. 需要做哪些东西**：模型/迁移、Service、接口路由、Celery 任务、前端页面/API、配置等执行项拆解。
   - **3. 交付内容与验收标准**：可验证的交付物、测试与检查命令、文档同步项。不写大段契约正文。
4. **同步 `plans/README.md` 索引表**：将未完成（`todo` / `in_progress` / `blocked`）的 Feature 更新到「当前待办索引」表；只维护待办，历史已交付能力以代码和 Obsidian 设计稿为准。
5. **开发过程中同步状态**：
   - 开始开发：把 `features.json` 对应 `status`（或对应 `subFeatures[].status`）与计划文档头部状态改为 `in_progress`，并同步 `plans/README.md`。
   - 完成验收：改为 `done`（Sub Feature 全部 `done` 时父 Feature 才改为 `done`），在计划文档标注完成要点与归档说明，并从 `plans/README.md` 待办表中移除/更新。
   - 实现过程中发现设计变更：先更新 Obsidian 设计文档，再调整 `dev_plane` 计划。

### 3.3 与 Obsidian 的链接格式

`dev_plane/plans/*.md` 中引用设计文档统一使用 `obsidian://` URI（路径不带 `.md`，中文做 URL encode）：

```markdown
- 主契约：[GitLab AI Code Review 设计](obsidian://open?vault=notes&file=homeops/ai-review/gitlab-ai-code-review-design)
```

当计划文档与 Obsidian 设计文档冲突时，先对照代码与用户最新确认结论，再同步两边；不要在计划文档里长期保留一套独立的设计定义。

### 3.4 本地预览看板

`index.html` 通过 `fetch('./features.json')` 加载数据，必须走 HTTP 访问（直接双击 `file://` 打开会被浏览器拦截导致加载失败）：

```bash
cd dev_plane/overview
python3 -m http.server 8899
# 浏览器打开 http://localhost:8899/ ，只改 features.json 后刷新页面即可
```

## 4. 常用命令与运行环境

### 4.1 开发环境与数据库安全红线（必须先读）

1. **开发环境下直接在容器中修改/调试，不要重构镜像**：
   - 开发 Compose（`docker-compose.dev.yml`）已把宿主机 `./backend` 挂载到容器内 `/homeops`，代码改动天然同步。遇到报错、依赖调试、服务重启或行为验证问题，优先直接通过 `docker compose -f docker-compose.dev.yml exec ...` 在容器内修改、运行和排查（例如重启容器内的 `runserver` / Celery 进程）。
   - **不要为了排查或验证开发问题去执行 `make build`、`make release`、`docker compose build` 或重建容器镜像**。镜像构建与推送只在用户明确要求发布/打包镜像，或确认必须重建基础依赖层并获得同意后执行。
   - 若 `.qoder/skills/` 里写着「依赖或 Dockerfile 变化后先执行 `make dev-build` / 重建镜像」，在开发调试阶段**以本条规则为准**，先说明原因并征得用户同意再考虑构建。

2. **数据库迁移未经授权严禁执行**：
   - 在没有得到用户**明确命令**的情况下，**严禁**执行 `python manage.py migrate`（包括 `--run-syncdb`、指定具体迁移文件或回滚迁移 `migrate <app> <prev>`），严禁执行 `sqlmigrate` 后的 SQL、手工 `ALTER TABLE` / DDL、数据回填/清洗 SQL 或 `manage.py shell` 中直接改库表结构的脚本。开发库、测试库、生产库一视同仁（仅 Django `manage.py test` 自动创建销毁的独立临时测试库除外，但须确认 settings 未指向外部真实库）。
   - 需要迁移时：先完成 Model 变更并**向用户说明待执行的迁移命令与影响**，等用户明确下令后再执行 `migrate`。
   - **隐式迁移陷阱**：`docker/backend/Dockerfile` 的生产启动 CMD 中包含 `python manage.py migrate --noinput`。因此在生产 Compose（`docker-compose.yml`）下执行 `up -d`、重启 backend 容器或部署发布时也会自动触发迁移——这类操作同样必须事先得到用户明确命令，不能借「重启服务」绕过迁移禁令。

3. **迁移文件只能通过命令生成，禁止手写**：
   - 需要新增迁移文件时，使用 Django 命令生成：`docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations <app>`（只生成 Python 迁移文件、不改动数据库表）。
   - **严禁手写 `migrations/00xx_*.py` 文件，严禁用 `touch`/编辑器凭空创建迁移文件，也严禁手工修改已生成迁移文件里的 `operations` 来绕过命令**。如果 `makemigrations` 生成结果不符合预期，改 Model 后重新用命令生成（未落库的新迁移文件可在说明后删除并由命令重新生成）；已共享/已落库的历史迁移不得修改。

### 4.2 常用命令

开发、测试、后端检查优先在 Docker 容器中执行（宿主机默认 Python 版本与依赖不一定匹配）：

```bash
# 启动 / 停止开发依赖与容器（读取根目录 .env）
make dev-up
make dev-down

# 进入开发容器交互调试（推荐排查问题先 exec 进去，不要重建镜像）
docker compose -f docker-compose.dev.yml exec backend bash

# 注意：docker-compose.dev.yml 中 backend 默认 command 为 sleep infinity
# 启动后端开发服务（在后台容器内）
docker compose -f docker-compose.dev.yml exec -d backend python manage.py runserver 0.0.0.0:8000

# 后端测试与 Django 检查（把 accounts 换成目标 App）
docker compose -f docker-compose.dev.yml exec backend python manage.py test accounts
docker compose -f docker-compose.dev.yml exec backend python manage.py check

# 迁移相关命令的权限区分（见 4.1 节）：
# 只读检查是否有未生成迁移的模型变更（--dry-run，不写文件、不改数据库，可直接跑）：
docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations --check --dry-run
# 用命令生成迁移文件（只生成文件、不执行 migrate；禁止手写）：
# docker compose -f docker-compose.dev.yml exec backend python manage.py makemigrations <app>
# 执行数据库迁移（必须得到用户明确命令后才允许执行，严禁擅自运行）：
# docker compose -f docker-compose.dev.yml exec backend python manage.py migrate

# 前端（在 frontend/ 目录，使用 pnpm）
cd frontend && pnpm install
pnpm -F @vben/web dev          # 本地开发服务
pnpm -F @vben/web typecheck    # vue-tsc 类型检查
pnpm -F @vben/web build        # 生产构建

# 镜像构建与生产发布/部署（非用户明确要求不执行；make deploy 必须得到用户明确确认）
make build
make release
make deploy
```

## 5. 代码与协作约定速查

- **后端**：
  - 新功能先读现状并在 Obsidian 形成设计再写业务代码；App 按业务域划分，目录与分层格式严格按第 1.3 节（App 放 `backend/apps/<app>/`，内部分 `services/`、`views/`、`serializers/` 包并在各自 `__init__.py` 导出公开项）。
  - 跨 App 调用只走对方公开 `services` 入口（`from apps.<app>.services import ...`）而非 ORM 直写或调用对方 View。
  - 所有异常消息、`code`、日志消息用英文，禁止记录密钥/Token/完整请求体；多步写操作放 `transaction.atomic()`，Celery 投递用 `transaction.on_commit()` 并保证任务幂等（只传主键/版本号等小参数）。
  - 数据库迁移严格遵守 4.1 节（迁移文件只用 `makemigrations` 命令生成，不手写，`migrate` 未经用户命令不执行）。
  - 详见 `.qoder/skills/django-backend-development/`（与本文件冲突时以 `AGENTS.md` 为准）。
- **前端**：`frontend/` 下目录和文件一律 `kebab-case`，入口 `index.vue` / `index.ts`；请求统一走 `requestClient`（响应已按 `code === 0` 解包出 `data`）；UI 优先 Vben 封装其次 Naive UI；新增文案同步 `zh-CN` / `en-US`。详见 `.qoder/skills/vue-frontend-development/`。注意：`.qoder/skills/` 为本地安装目录，若重装后文档路径规则被还原，以本文件 `AGENTS.md` 为准。
- **Git 提交**：遵循 Conventional Commits（`feat: xxx`、`fix: xxx`、`refactor: xxx`、`docs: xxx`、`chore: xxx`）。除非用户明确要求，不主动执行 `git commit`、`git push` 或部署生产。
