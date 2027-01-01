# HomeOps

HomeOps 是一个面向内网环境的运维工具集成平台，围绕统一认证、AI 助手、知识库和 Agent Skill 管理等方向持续建设。

## 功能方向

- 统一认证与用户管理
- AI 助手与工具调用
- 知识库与向量检索
- Agent Skill 管理
- 系统运行配置

项目仍在持续开发，具体功能与使用方式会逐步完善。

## 技术栈

- **后端**：Django、Django REST Framework、Celery、uWSGI
- **前端**：Vue 3、Vite、Vben Admin、Naive UI
- **数据与任务**：PostgreSQL + pgvector、Redis、Elasticsearch
- **部署**：Docker Compose、GitLab CI

## 快速开始

在项目根目录配置 `.env`，填写数据库和 OIDC 等必要环境变量，然后根据环境选择启动方式。

### 生产环境

```bash
make deploy
```

该命令拉取镜像并启动完整服务，默认访问地址：

- 前端：<http://localhost:9000>
- 后端 API：<http://localhost:8000/api/>

### 开发环境

```bash
# 启动开发环境容器
make dev-up

# 启动前端开发服务
cd frontend
pnpm install
pnpm dev
```

停止开发环境：

```bash
make dev-down
```

## 目录结构

```text
backend/    Django 后端与各业务模块
frontend/   Vben Admin 前端项目
docker/     Dockerfile 与服务数据目录
dev_plane/  迭代计划看板与子任务拆解（plans 通过链接关联设计文档）
```

## 设计文档

设计文档、技术方案与工程规范统一维护在 Obsidian vault `notes` 的 `homeops/` 目录（本机路径 `/Users/hongweihuang/Project/note/Note-repository/homeops`，总索引见其中 `README.md`），代码仓库内不再保留 `docs/` 目录。AI Agent 的文档读写、Obsidian MCP 用法及开发规范详见 [AGENTS.md](AGENTS.md)。
