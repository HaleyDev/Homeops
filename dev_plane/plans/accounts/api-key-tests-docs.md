# 开发计划：测试回归与设计文档收尾（accounts-api-key / 子项 5）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `accounts-api-key`（子 Feature：测试与收尾） |
| 所属模块 | 账户与认证（backend/accounts/tests 或 tests.py + docs 收尾） |
| 状态 / 优先级 | 已完成 / P1（`accounts/tests_api_key.py` 8 个用例通过，文档已同步） |
| 里程碑 | M4 平台增强：2026-12-22 ~ 2027-01-05 |
| 涉及范围 | `accounts` 测试代码、`manage.py check`、回归测试、`homeops/accounts-auth/api-key-auth-design`（Obsidian 笔记） 状态回填 |
| 前置依赖 | 子项 1～4 全部完成 |

## 关联设计文档

- [API Key 鉴权设计](obsidian://open?vault=notes&file=homeops/accounts-auth/api-key-auth-design)：第 9 节（测试计划）、第 10 节（已确认的边界决策与完成核对）。

## 现在要做什么

按设计文档第 9 节补齐自动化测试并跑通回归，确认既有 JWT 登录、公开端点和 `ai_review` 现状未被破坏，最后把设计文档状态同步为最终实现。

明确不做：不在收尾阶段顺手收紧 `ai_review` 的 `AllowAny`、不做前端页面或 CI 改造。

## 需要做哪些东西

1. **测试文件**：在 `backend/accounts/` 下新增测试文件（如 `tests_api_key.py`，避免改动既有测试逻辑；若 `accounts` 已有合适测试文件可独立 class 追加），使用 `TestCase`（PostgreSQL 测试库）与 DRF `APIClient`。
2. **Model / Service 用例**：
   - 创建 Key 后 `key_ciphertext != 明文` 且非空，`decrypt_user_api_key` 还原与明文一致；`api_key.is_valid(plaintext)` 为真；
   - `is_active` 默认 `True`，置 `False` 保存后可再改回 `True`（可逆开关），继承的 `revoked` 列保持 `False`；
   - 删除绑定 `User` 级联删除其 `UserApiKey`。
3. **认证与并存用例**：
   - 有效 Key（`Authorization: Api-Key <key>`）调 `/api/auth/me` 返回 200 且 `user.id`/`username` 为绑定用户；
   - 无效 Key、被手动停用（Key `is_active=False`）的 Key、过期 Key、`expiry_date` 为空（永不过期正向用例）、绑定用户 `is_active=False` 的 Key 分别断言预期（停用/过期等异常场景均为 401，永久有效场景 200；Key 停用后重新启用原 Key 恢复 200）；
   - 有效 JWT 请求 `/api/auth/me` 仍为 200（JWT 回归）；
   - `DEFAULT_AUTHENTICATION_CLASSES` 中 `JWTAuthentication` 排在 `UserApiKeyAuthentication` 之前。
4. **管理接口与防自举用例**：
   - 超管 JWT 创建返回 201 且含明文；非超管 JWT 创建/列表/启停/续签返回 403；
   - 用「超管绑定的 API Key」调管理接口返回 401（验证强制 JWT 防自举）；
   - 列表/详情/reveal 响应检查：`reveal` 含明文，列表与详情不含 `api_key`、`hashed_key`、`key_ciphertext`、主键 `id` 与 `revoked`；
   - `user_id` 不存在返回 400，不存在 `prefix` 返回 404（含启停与续签）；
   - 启停用例：`POST .../status` 传 `is_active=false` 后原 Key 调 `/api/auth/me` 返回 401，再传 `is_active=true` 恢复 200；重复设置相同状态幂等 200；`is_active` 缺失或为 `null` 返回 400；
   - 续签用例：过期且 `is_active=True` 的 Key 续签后 `is_usable=True` 且原 Key 字符串调 `/api/auth/me` 恢复 200（明文与 `hashed_key`/`key_ciphertext` 不变）；被手动停用（`is_active=False`）的 Key 续签返回 200 但 `is_active` 不变且仍 401；`expiry_date` 为过去时间或 `null` 返回 400。
5. **密钥与日志脱敏用例**：`patch.dict(os.environ, ...)` 替换为另一把合法 Fernet key 模拟解密失败，断言抛受控 500 英文异常且日志不含明文、密文或 `Authorization` 头。
6. **回归执行（容器内命令，Makefile 无 test 目标）**：
   - `docker compose exec -T backend python manage.py test accounts`（或容器内 `python manage.py test accounts`）；
   - `python manage.py test ai_review`（确认既有评审测试不受影响）；
   - `python manage.py check`；
   - 确认 `python manage.py makemigrations --check --dry-run` 无遗漏模型变更。
7. **文档与看板收尾**：
   - 更新 `homeops/accounts-auth/api-key-auth-design`（Obsidian 笔记）：状态改为 `Implemented`，如有实现偏差同步字段/接口/命令描述，核对无占位符或敏感值；
   - 本文件与子项 1～4 的计划文档标注完成要点；将 `dev_plane/overview/features.json` 中 `accounts-api-key` 及 5 个 `subFeatures` 状态改为 `done`（`plans/` 文档保留归档说明）。

## 交付内容

- `accounts` API Key 专项自动化测试代码。
- 容器内 `manage.py check`、`accounts` 与 `ai_review` 测试全部通过的结果。
- 同步为 `Implemented` 的设计文档与更新后的 `features.json` 看板状态。

## 验收标准

- 上述测试与 Django 检查在容器内全部通过，无失败或 skip 掩盖核心断言。
- 既有 JWT 登录链路（`/api/auth/login`、Bearer 请求）与公开端点行为无回归。
- `ai_review` 的 `permission_classes` 仍保持 `[AllowAny]`，未被本需求顺手修改。
