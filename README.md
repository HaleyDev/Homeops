# HomeOps

HomeOps 是一个面向内网环境的智能运维平台，围绕统一认证、AI 助手、研发效能、知识库与 Agent 能力生态持续建设，并计划从「运维工具集成平台」逐步演进为「多 Agent 协作与任务执行平台」。

## 功能方向

- **统一认证与权限**：支持 GitLab OIDC 登录、JWT 会话、API Key 签发与管理，以及管理员/普通用户角色权限控制。
- **AI 智能助手**：基于 Google ADK 的流式对话助手，支持知识检索、工具调用与子 Agent 协作，过程追踪（Process Trace）持续完善中。
- **AI 代码评审（CI 中心）**：面向 GitLab MR 的自动代码评审、评审结果查询与评论回写、合并门禁控制，并提供前端评审任务看板。
- **知识库**：支持文档上传、异步分块向量化、向量/混合检索与知识库管理配置，为 AI 助手提供领域知识来源。
- **技能中心（Skill Hub）**：提供 Skill 上传、版本与标签管理、安装提示生成，以及符合 Agent Skills Discovery 规范的公开发现与下载端点。
- **共享记忆**：提供文档型共享记忆管理、异步向量化与并发编辑保护，并通过 MCP 工具和内置助手本地工具供 Agent 读写复用。
- **MCP 网关与工具接入**：集中管理 MCP 服务暴露与工具配置，对外挂载独立的 MCP 服务入口，支撑 Agent 工具生态扩展。
- **模型与系统配置**：统一管理模型供应商、LLM / Embedding 模型及加密存储的密钥，并提供平台级运行配置。

> 项目仍在持续迭代，部分方向（如完整 RBAC、单测生成、日志中心等）仍在建设中；当前实现进度以代码与 `dev_plane` 台账为准。

## 远景与演进规划

长期愿景是让 HomeOps 成为内网环境下「能感知上下文、能调度工具、能协同执行、能闭环复盘」的多 Agent 运维平台。

- **近期：夯实平台底座与质量门禁**：补齐细粒度 RBAC 与配置审计；完善 AI Code Review 合并门禁、评论回写与 AI 单测生成；推进 Agent 过程追踪、知识库检索调试，以及前后端测试与构建检查进 CI。
- **中期：完善 Agent 能力生态与共享上下文**：打通 Skill Hub 与 Agent 运行时的技能动态加载和依赖锁定；扩展 MCP 工具接入与统一追踪；完善跨 Agent 共享记忆的写安全与工具体系。
- **中长期：建设多 Agent 协作基础设施**：构建任务中心（Task Center）、编排器（Orchestrator）与 Worker Runtime，支持复杂运维任务拆解、多 Agent 分工与并行执行、状态追踪及人工介入。
- **运维闭环与工程化**：建设集中式日志中心并关联 AI 任务执行日志，结合权限、审计、可观测与 CI/CD 自动部署，逐步形成「问题发现 → 分析决策 → 执行修复 → 复盘沉淀」的运维闭环。

具体 Feature 拆解、优先级与里程碑以 [dev_plane/overview/features.json](dev_plane/overview/features.json) 和 [dev_plane/plans](dev_plane/plans/README.md) 为准。

## 技术栈

- **后端与任务**：Django、Django REST Framework、Celery、uWSGI / Uvicorn
- **AI 与 Agent**：Google ADK、Claude Agent SDK、MCP（Model Context Protocol）
- **前端**：Vue 3、TypeScript、Vite、Vben Admin、Naive UI（pnpm monorepo）
- **数据与存储**：PostgreSQL + pgvector、Redis、Elasticsearch
- **部署与交付**：Docker Compose、Makefile、GitLab CI、私有镜像仓库

## 快速开始

先在项目根目录准备 `.env`，配置数据库（`POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD`）、OIDC 及业务所需的环境变量。

### 生产环境

```bash
# 如需本机重新构建并推送前后端镜像（可选；仅拉取已有镜像部署时无需执行）
make release

# 拉取最新镜像并启动/更新全部生产服务
make deploy
```

镜像名称与标签默认由 `Makefile` 中的 `REGISTRY`、`IMAGE_NAMESPACE`、`IMAGE_TAG` 决定，可通过同名环境变量覆盖。默认访问地址：

- 前端：<http://localhost:9000>
- 后端 API：<http://localhost:8000/api/>

生产 Compose 会将当前目录的 `./backend` 挂载到后端相关容器中；后端容器启动时会自动执行 `python manage.py migrate --noinput`，发布涉及表结构变更的版本前请先确认迁移内容。

### 开发环境

```bash
# 启动开发依赖与后端常驻容器（不包含前端）
make dev-up

# 后端容器默认以 sleep infinity 常驻，在容器内启动 Django 开发服务（支持热重载）
docker compose -f docker-compose.dev.yml exec -d backend python manage.py runserver 0.0.0.0:8000

# 启动前端 Vite 开发服务
cd frontend
pnpm install
pnpm dev
```

停止开发环境容器：

```bash
make dev-down
```

## CI/CD

仓库使用 [.gitlab-ci.yml](.gitlab-ci.yml) 驱动 GitLab CI：

- **Merge Request 门禁**：目标分支为 `main` 或 `dev` 的 MR 会执行 AI Code Review 流程（触发评审 → 查询结果 → 回写评论），评审不通过则阻塞合并。评审链路依赖 CI/CD 变量 `HOMEOPS_API_KEY` 与 `HOMEOPS_URL`。
- **合入 `main` 自动部署**：push 到 `main`（如合入 `main`），或在 GitLab 页面对 `main` 手动执行 **Run pipeline** 时，由 `gti-host` shell Runner（部署服务器本机）执行 `deploy` 任务，拉取 `DEPLOY_DIR` 中 Compose 配置指定的最新镜像并更新服务。

CI 只负责拉取已有镜像部署，不负责构建或推送镜像。由于仓库的生产 Compose 默认把 `./backend` 挂载到容器 `/homeops`，`deploy` 任务会生成一个用完即删的临时 Compose 覆盖文件（`volumes: !override`），仅对本次部署移除 `backend`、`homeops-mcp`、`celery-worker` 的整目录源码挂载。这样后端代码和依赖都来自同一个拉取的镜像，无需同步 `DEPLOY_DIR` 源码。

业务数据的持久化挂载会保留：

- **知识库与日志**：继续分别挂载 `$DEPLOY_DIR/docker/knowledge` → `/data/knowledge` 和 `$DEPLOY_DIR/logs` → `/homeops/logs`。
- **Skill Hub 上传的 ZIP 包**：`backend` 负责上传与下载，AI Review 的 Celery 任务还会通过 `_prepare_review_skills` 读取 ZIP 并导出到评审工作区，因此 `backend`、`homeops-mcp`、`celery-worker` 会统一设置 `SKILL_HUB_ROOT=/data/skill-hub`，并把 `$DEPLOY_DIR/backend/data/skill-hub`（原默认宿主存储目录）挂载到 `/data/skill-hub`，确保三个服务读取同一份已有 Skill 包且重建容器后不丢失。
- **内置 Skill 与 AI Review 临时工作区**：内置 Skill Markdown 随镜像打包发布，直接读取镜像内版本；AI Review 工作区属于任务结束即清理的临时检出目录，无需持久化挂载。

自动部署需满足以下前提：

1. 在 GitLab **Settings → CI/CD → Variables** 配置 `DEPLOY_DIR`，指向部署机上持久化部署目录的绝对路径，且目录内已放置生产 `.env` 和 `docker-compose.yml`。
2. `DEPLOY_DIR` 下的数据与日志目录对 Runner 运行用户可写，Runner 用户具备 Docker / Docker Compose 权限且已完成私有镜像仓库登录。
3. Runner 上的 Docker Compose 版本需支持 `!override` 合并标签（现代 Compose v2 均支持）。

## 目录结构

```text
backend/                  Django 后端工程
├── apps/                 业务 App（accounts、ai_assistant、ai_review、knowledge、skill_hub、memory、mcp_gateway 等）
├── backend/              项目配置包（settings、urls、celery、wsgi/asgi）
└── utils/                公共基础设施封装（MCP、GitLab 客户端等）
frontend/                 Vue 3 + Vben Admin 前端 monorepo（主应用在 frontend/web）
docker/                   前后端 Dockerfile、数据库初始化与挂载数据目录
dev_plane/                功能台账与迭代开发计划（overview/features.json、plans/）
Makefile                  镜像构建/推送与开发、生产环境启停的统一命令入口
.gitlab-ci.yml            AI Code Review 门禁与 main 分支自动部署流水线
```

## 设计文档与协作规范

- **设计契约与未来方案**：统一维护在 Obsidian vault `notes` 的 `homeops/` 目录（总索引见 vault 内 `homeops/README.md`），代码仓库内不存放 `docs/`。
- **开发计划与进度**：维护在仓库 [dev_plane/](dev_plane/plans/README.md)，通过链接关联 Obsidian 设计稿。
- **工程规范**：目录分层、迁移红线、环境与协作约定详见 [AGENTS.md](AGENTS.md)。
