# 开发计划：通用消息通知表与首页/顶栏通知展示（setting-notification-center）

| 项目 | 内容 |
| --- | --- |
| Feature ID | setting-notification-center |
| 所属模块 | 系统设置（`system_setting`）+ 共享记忆（`memory`）+ 知识库（`knowledge`）+ 前端首页与顶栏 |
| 状态 / 优先级 | 已完成（done；开发库已执行 `0006` 与 `0007` 迁移） / P1 |
| 里程碑 | M4 平台增强：2027-01-02 ~ 2027-01-02 |
| 涉及范围 | `system_setting` 新增 `Notification` 表与只读接口、`memory`/`knowledge` 录入成功后调用通知写入 service、前端 `/home` 通知面板与 `layouts/basic.vue` 顶栏通知铃铛 |
| 前置依赖 | 迁移文件 `backend/apps/system_setting/migrations/0006_notification.py` 已由 `makemigrations` 命令生成并在开发库执行 |

## 关联设计文档

- 当前执行环境未挂载 Obsidian MCP，目标契约记录在本计划中；用户核心结论：通知表建在 `system_setting` 且要通用，现阶段只接入「记忆录入」和「知识库录入」两类事件，两个业务 App 只负责调用消息写入，前端在首页与通知铃铛两处展示「谁上传/录入了什么」。

## 1. 现在要做什么

- 通用通知表不绑定具体业务模型，`event_type` 不加固定 choices 约束，后续其他业务域可直接写入新的 `event_type`。
- 现阶段接入两类事件：
  - `memory.created`：共享记忆创建成功（HTTP 上传与 Agent/MCP `create_memory_for_agent` 均覆盖）后写入，`link='/agent-center/memory'`。
  - `knowledge.document_uploaded`：知识库文档上传事务提交后写入，`link='/system-setting/knowledge-base'`。
- 写入时机均在主业务事务提交后（`transaction.on_commit`），且通知写入异常只记录英文 `WARNING` 日志，不影响主业务。

## 2. 数据、接口与调用契约

### 表 `system_setting_notification`（Model `Notification`）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | BigAutoField | 主键 |
| `event_type` | CharField(64, db_index) | 通用事件类型字符串（如 `memory.created`） |
| `status` | CharField(20, choices=`unread`/`read`, default=`unread`, db_index) | 已读/未读状态（`0007_notification_status.py` 新增） |
| `title` | CharField(200) | 通知标题（如「记忆录入」「知识库录入」） |
| `content` | CharField(500, blank, default='') | 通知正文（谁录入了什么） |
| `actor` | FK(AUTH_USER_MODEL, null=True, SET_NULL) | 操作人，可空 |
| `actor_name` | CharField(150, blank, default='') | 写入时的操作人显示名快照（`first_name` 优先，否则 `username`） |
| `link` | CharField(500, blank, default='') | 前端点击跳转的内部路由地址 |
| `extra_data` | JSONField(default=dict) | 扩展业务主键等上下文（如 `memory_id`、`document_id`） |
| `created_at` | DateTimeField(auto_now_add, db_index) | 创建时间 |

- 排序：`ordering = ['-created_at', '-id']`。
- 公开 service（`from apps.system_setting.services import ...`）：
  - `create_notification(*, event_type, title, content='', actor=None, link='', extra_data=None)`：长度非法抛英文 `ValueError`。
  - `list_notifications(*, limit=20, event_type=None)`：按时间倒序返回，支持按 `event_type` 过滤。
  - `EVENT_TYPE_MEMORY_CREATED = 'memory.created'`、`EVENT_TYPE_KNOWLEDGE_DOCUMENT_UPLOADED = 'knowledge.document_uploaded'`、`resolve_user_display_name(user)`。

### HTTP 接口

- `GET /api/system-setting/notifications/?limit=20&event_type=<可选>&status=unread|read`，权限 `IsAuthenticated`。
- 响应 `ok({'items': [...]})`，item 字段：`id, event_type, status, title, content, actor, actor_name, link, extra_data, created_at`。
- `POST /api/system-setting/notifications/<id>/read/`：标记单条为已读，返回更新后的 `item`，不存在返回 404。
- `POST /api/system-setting/notifications/read-all/`：全部标记为已读，返回 `{'updated': count}`。
- `limit` 由 Serializer 校验（1~100，默认 20），`status` 仅允许 `unread`/`read`，非法返回 400。

### 前端契约

- API：`getSystemNotificationsApi(limit = 20)`（`#/api/system-setting`）。
- 共享状态：Pinia `useNotificationStore`（`#/store/notification`，并在 `#/store` re-export），两端共用一份列表与加载状态。
- 已读状态直接落库在 `Notification.status`（不再用 localStorage 高水位）；顶栏红点由 `unreadItems` 是否非空决定。
- 两处展示：
  - 首页 `/home`：`views/home/components/notification-panel.vue` 展示全部通知（含未读/已读标签），点击跳转并调用接口标记已读。
  - 顶栏铃铛：`layouts/basic.vue` 只渲染 `store.unreadItems`（仅未读），传 `:show-clear="false"` 隐藏「清空通知」按钮（`packages/effects/layouts` 的 `Notification` 新增可选 prop `showClear`，默认 `true` 不影响其他使用方），无本地清空入口；点击某条或点「全部已读」调用后端接口更新 `status` 后从未读列表移除。

## 3. 交付与验证

- 后端：`apps.system_setting tests`（含新增 `NotificationTests` 5 例）、`apps.knowledge`、`apps.memory` 共 132 个测试通过；`manage.py check` 与 `makemigrations --check --dry-run` 通过。
- 前端：Vitest `web/` 全量 123 个测试通过（含新增 `notification.spec.ts`、更新 `home.spec.ts` 与 `overview.spec.ts`）；`pnpm -F @vben/web typecheck` 通过；中英文 `page.json` JSON 校验通过。
- 迁移状态：已按用户确认在开发库执行 `python manage.py migrate system_setting`，应用 `system_setting.0006_notification` 成功。对应命令：

```bash
docker compose -f docker-compose.dev.yml exec backend python manage.py migrate system_setting
```
