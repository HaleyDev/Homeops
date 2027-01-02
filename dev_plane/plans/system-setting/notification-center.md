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
| `event_type` | CharField(64, db_index) | 通用事件类型字符串（`memory.created` 等） |
| `title` | CharField(200) | 通知标题（如「记忆录入」「知识库录入」） |
| `content` | CharField(500, blank, default='') | 通知正文（谁录入了什么） |
| `actor` | FK(AUTH_USER_MODEL, null=True, SET_NULL) | 操作人，可空 |
| `actor_name` | CharField(150, blank, default='') | 写入时的操作人显示名快照（`first_name` 优先，否则 `username`） |
| `recipient` | FK(AUTH_USER_MODEL, null=True, blank=True, CASCADE) | 指定接收人（`0008` 新增）：`NULL` 为全员可见广播，非空为仅该用户可见的定向通知；`CASCADE` 防止用户删除后定向通知意外变成全员可见 |
| `link` | CharField(500, blank, default='') | 前端点击跳转的内部路由地址 |
| `extra_data` | JSONField(default=dict) | 扩展业务主键等上下文（如 `memory_id`、`document_id`） |
| `created_at` | DateTimeField(auto_now_add, db_index) | 创建时间 |

> 注：原 `Notification.status` 全局状态列在 `0008` 移除，已读状态改为由下表 `NotificationReadStatus` 按用户记录。

- 排序：`ordering = ['-created_at', '-id']`。
- 公开 service（`from apps.system_setting.services import ...`）：
  - `create_notification(*, event_type, title, content='', actor=None, link='', extra_data=None, recipient=None)`：长度非法抛英文 `ValueError`；`recipient=None` 全员广播（默认），传已保存 User 实例则定向发送（未保存实例抛英文 `ValueError` 防误发全员）。
  - `list_notifications(*, user, limit=20, event_type=None, status=None)`：只返回当前用户可见（广播或本人定向）的通知，按时间倒序；`is_read` 通过 `Exists(NotificationReadStatus...)` 注解按当前用户计算，`status=unread|read` 按当前用户过滤。
  - `visible_notifications_for(user)`：返回当前用户可见通知 queryset。
  - `mark_notification_read(notification_id, *, user)`：校验通知对当前用户可见后 `get_or_create` 写入该用户的已读记录（幂等），不可见或不存在返回 `None`（视图 404）。
  - `mark_all_notifications_read(*, user)`：仅对当前用户可见且尚未读的通知批量插入 `NotificationReadStatus`（`bulk_create(ignore_conflicts=True)`），返回新标记条数，绝不影响其他用户。
  - `EVENT_TYPE_MEMORY_CREATED = 'memory.created'`、`EVENT_TYPE_KNOWLEDGE_DOCUMENT_UPLOADED = 'knowledge.document_uploaded'`、`resolve_user_display_name(user)`。

### 已读表 `system_setting_notificationreadstatus`（Model `NotificationReadStatus`，`0008` 新增）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | BigAutoField | 主键 |
| `notification` | FK(Notification, CASCADE, related_name='read_statuses') | 所属通知 |
| `user` | FK(AUTH_USER_MODEL, CASCADE, related_name='notification_read_statuses') | 已读用户 |
| `read_at` | DateTimeField(auto_now_add) | 首次标记已读时间 |

- 约束：`UniqueConstraint(notification, user)`（`uniq_notification_read_per_user`）；索引：`(user, notification)`（`idx_notification_read_user`）。

### HTTP 接口

- `GET /api/system-setting/notifications/?limit=20&event_type=<可选>&status=unread|read`，权限 `IsAuthenticated`。
- 响应 `ok({'items': [...]})`，item 字段：`id, event_type, status, title, content, actor, actor_name, recipient_id, recipient_name, link, extra_data, created_at`（其中 `status` 为当前用户的未读/已读状态）。
- `POST /api/system-setting/notifications/<id>/read/`：标记单条为已读，返回更新后的 `item`，不存在返回 404。
- `POST /api/system-setting/notifications/read-all/`：全部标记为已读，返回 `{'updated': count}`。
- `limit` 由 Serializer 校验（1~100，默认 20），`status` 仅允许 `unread`/`read`，非法返回 400。

### 前端契约

- API：`getSystemNotificationsApi(limit = 20)`（`#/api/system-setting`）。
- 共享状态：Pinia `useNotificationStore`（`#/store/notification`，并在 `#/store` re-export），两端共用一份列表与加载状态。
- 已读状态落库在 `NotificationReadStatus`（按用户隔离，不用 localStorage 高水位）；顶栏红点由当前用户拉取的 `unreadItems` 是否非空决定。
- 首页通知面板对 `recipient_id !== null` 的定向通知展示「仅发给 {name}」（i18n `page.home.notificationDirectedTo`）标签。
- 两处展示：
  - 首页 `/home`：`views/home/components/notification-panel.vue` 展示全部通知（含未读/已读标签），点击跳转并调用接口标记已读。
  - 顶栏铃铛：`layouts/basic.vue` 只渲染 `store.unreadItems`（仅未读），传 `:show-clear="false"` 隐藏「清空通知」按钮（`packages/effects/layouts` 的 `Notification` 新增可选 prop `showClear`，默认 `true` 不影响其他使用方），无本地清空入口；点击某条或点「全部已读」调用后端接口更新 `status` 后从未读列表移除。

## 3. 交付与验证

- 后端：`apps.system_setting tests`（含新增 `NotificationTests` 5 例）、`apps.knowledge`、`apps.memory` 共 132 个测试通过；`manage.py check` 与 `makemigrations --check --dry-run` 通过。
- 前端：Vitest `web/` 全量 123 个测试通过（含新增 `notification.spec.ts`、更新 `home.spec.ts` 与 `overview.spec.ts`）；`pnpm -F @vben/web typecheck` 通过；中英文 `page.json` JSON 校验通过。
- 迁移状态：`0006_notification` 与 `0007_notification_status` 已在此前经用户确认应用到开发库。
- 多用户隔离与定向通知修复（分支 `fix/notification-user-read-scope`）：`0008_remove_notification_status_notification_recipient_and_more.py` 已由容器 `makemigrations` 生成（未手写），**尚未执行 `migrate`**（需用户明确下令后执行；注意原全局 `status` 列删除后，历史通知对已读用户也会重新以未读开始）。新增多用户隔离测试 `test_read_status_isolated_per_user_and_directed_recipient` 覆盖 A 已读不影响 B、定向通知仅接收人可见/可标记、唯一约束与未保存接收人校验。修复命令：

```bash
docker compose -f docker-compose.dev.yml exec backend python manage.py migrate system_setting
```
