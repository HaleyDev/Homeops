# 开发计划：自研 API Key 认证类与全局认证链接入（accounts-api-key / 子项 3）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `accounts-api-key`（子 Feature：认证类） |
| 所属模块 | 账户与认证（backend/accounts + backend/settings.py） |
| 状态 / 优先级 | 已完成 / P1（`accounts/authentication.py` 与 `settings.py` 认证链已落地，容器内 9 个场景验证通过） |
| 里程碑 | M4 平台增强：2026-12-22 ~ 2027-01-05 |
| 涉及范围 | 新增 `accounts/authentication.py`；修改 `settings.py` 的 `DEFAULT_AUTHENTICATION_CLASSES` |
| 前置依赖 | 子项 1（`UserApiKey` 模型与迁移已就绪） |

## 关联设计文档

- [API Key 鉴权设计](obsidian://open?vault=notes&file=homeops/accounts-auth/api-key-auth-design)：第 2 节（API Key 请求认证流程）、第 4.3 节（错误契约）、第 5.3 节（认证类）、第 5.8 节（settings 配置）。

## 现在要做什么

自研 DRF 认证类，把请求头中的 API Key 解析为 `UserApiKey` 记录，校验通过后返回其绑定的 `User`，使 `request.user` 自动等于绑定用户；同时与现有 JWT 认证并存。

明确不做：不引入 scope 权限范围控制，不改 `ai_review` 的 `AllowAny`，不配置 `API_KEY_CUSTOM_HEADER`。

## 需要做哪些东西

1. **新增 `backend/accounts/authentication.py`**：`class UserApiKeyAuthentication(BaseAuthentication)`（继承 `rest_framework.authentication.BaseAuthentication`）。
2. **请求头解析**：复用 `rest_framework_api_key.permissions.KeyParser()`（模块级实例或方法内实例化），默认解析 `Authorization: Api-Key <key>`；`Bearer` 前缀会被 `KeyParser` 忽略返回 `None`。本期不设置 `API_KEY_CUSTOM_HEADER`。
3. **认证主流程 `authenticate(self, request)`**：
   - `raw_key = self.key_parser.get(request)`，为空则 `return None`（交给链上其他认证类或按匿名处理）；
   - 用 `UserApiKey.objects.get_usable_keys().select_related('user').filter(prefix=prefix).first()` 按 `raw_key` 的 `.` 前缀一次查出记录并预取 `user`（避免 `get_from_key` 未预取 `user` 造成的额外查询）；
   - 无记录或 `not api_key.is_valid(raw_key)`（库模型公开方法，SHA-512 常量时间校验）→ 抛 `AuthenticationFailed('Invalid API key.')`；
   - `not api_key.is_active`（Key 自身被手动停用）→ 抛 `AuthenticationFailed('API key is disabled.')`；
   - `api_key.has_expired` → 抛 `AuthenticationFailed('API key has expired.')`；
   - `not api_key.user.is_active` → 抛 `AuthenticationFailed('User account is disabled.')`；
   - 全部通过返回 `(api_key.user, api_key)`，由 DRF 自动设置 `request.user` 与 `request.auth`。
4. **认证响应头行为**：不覆写 `authenticate_header`（默认返回 `None`），保持 401 响应的 `WWW-Authenticate` 由链首 `JWTAuthentication` 提供（`Bearer realm="api"`）。
5. **注册到全局认证链**：`backend/backend/settings.py` 的 `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']` 改为元组：
   - 第一项保留 `'rest_framework_simplejwt.authentication.JWTAuthentication'`；
   - 第二项追加 `'accounts.authentication.UserApiKeyAuthentication'`。
6. **安全约束**：代码与日志中禁止打印 `raw_key`、`request.headers` 或 `request.META`；主动异常消息为英文。

## 交付内容

- 新增 `backend/accounts/authentication.py`。
- 更新后的 `backend/backend/settings.py`（`DEFAULT_AUTHENTICATION_CLASSES` 包含 JWT + API Key 两个认证类）。

## 验收标准

- 有效 API Key 请求任意默认 `IsAuthenticated` 接口（如 `/api/auth/me`）返回 200，且返回的用户身份等于 Key 绑定的 `User`。
- 无效、被手动停用（Key `is_active=False`）、已过期（`expiry_date` 早于当前时间）、绑定用户 `is_active=False` 四种场景均返回 HTTP 401 及对应英文消息；停用后重新启用（`is_active=True`）原 Key 立即恢复可用。
- 同一请求带有效 JWT（`Authorization: Bearer <token>`）且不带 API Key 时，仍按原 JWT 用户认证通过；`accounts` 的 login/refresh/logout 因显式 `authentication_classes = []` 不受影响。
- `python manage.py check` 通过。
