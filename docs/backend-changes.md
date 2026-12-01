# 后端改动清单（GitLab OIDC）

> 状态：讨论稿，未拍板不写代码。仅评估改动范围。
> 环境信息见 `gitlab-oidc-plan.md` 第〇节（GitLab @ 192.168.199.123:9090 已实测）。

## 改动总览

| # | 文件 | 类型 | 改动量 | 内容 |
|---|------|------|--------|------|
| 1 | `backend/requirements.txt` | 修改 | +1 行 | 新增 `mozilla-django-oidc`（requests 是其传递依赖，无需显式加） |
| 2 | `backend/backend/settings.py` | 修改 | 约 +35 行 | OIDC 配置项、AUTHENTICATION_BACKENDS、AUTH_USER_MODEL、FRONTEND_URL |
| 3 | `backend/accounts/oidc_auth.py` | 新建 | 约 40~60 行 | GitLabOIDCBackend（身份解析 + 基于 groups claim 的角色映射） |
| 4 | `backend/accounts/views.py` | 修改 | 约 +20 行 | GitLabOIDCCallbackView（复用 set_refresh_cookie） |
| 5 | `backend/accounts/urls.py` | 修改 | +3 行 | authenticate / callback / logout 三条路由 |
| 6 | `backend/accounts/models.py` | 新建 | 约 10 行 | 自定义 User（AbstractUser + `gitlab_sub` 字段，决策点 2 已定 A） |
| 7 | 数据库 | 一次迁移 | - | 切换 AUTH_USER_MODEL + `gitlab_sub` 字段；见下方数据迁移说明 |

**结论：核心改动集中在 1 个新文件 + 2 个文件的少量追加，现有 `LoginView` / `RefreshView` / `LogoutView` 完全不动。**

## 各文件具体内容

### 1. requirements.txt
```
mozilla-django-oidc==4.x
```

### 2. settings.py（实际值）
- `INSTALLED_APPS` 加 `'mozilla_django_oidc'`
- `AUTH_USER_MODEL = 'accounts.User'`（配合 models.py 新增，见决策点 2）
- `AUTHENTICATION_BACKENDS`：`GitLabOIDCBackend` + 默认 `ModelBackend`（保住账号密码登录）
- 新增配置（值已按实测环境确定，代码里仍走 `os.environ` 注入，docker-compose 的 env_file 提供）：
  ```python
  OIDC_RP_CLIENT_ID = os.environ.get("OIDC_RP_CLIENT_ID", "")
  OIDC_RP_CLIENT_SECRET = os.environ.get("OIDC_RP_CLIENT_SECRET", "")
  OIDC_OP_AUTHORIZATION_ENDPOINT = "http://192.168.199.123:9090/oauth/authorize"
  OIDC_OP_TOKEN_ENDPOINT = "http://192.168.199.123:9090/oauth/token"
  OIDC_OP_USER_ENDPOINT = "http://192.168.199.123:9090/oauth/userinfo"
  OIDC_OP_JWKS_ENDPOINT = "http://192.168.199.123:9090/oauth/discovery/keys"
  OIDC_RP_SIGN_ALGO = "RS256"
  OIDC_RP_SCOPES = "openid profile email read_api"
  FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://192.168.199.123:9000/")
  ```
  > 四个端点已通过发现文档实测确认，GitLab 地址变化时只改环境变量。

### 3. accounts/oidc_auth.py（新建）
- `GitLabOIDCBackend(OIDCAuthenticationBackend)`
- `create_user` / `update_user`：解析 sub / email / name
- 角色映射：**优先直接读 id_token 的 `groups` / `groups_direct` /
  `groups/owner` 等 claim**（已实测该 GitLab 支持这些 claim，见主方案发现 1），
  仅当 claim 缺失时再回退调 GitLab API。相比原方案，正常路径零 API 调用、
  无需存 access_token 进 session，代码更短（待实测确认 claim 返回情况）。

### 4. accounts/views.py（追加）
- `GitLabOIDCCallbackView(OIDCAuthenticationCallbackView)`：登录成功后
  `RefreshToken.for_user(user)` + 复用 `set_refresh_cookie` + 302 到
  `FRONTEND_URL + 'auth/redirect'`（前端中转页，见 frontend-changes.md 方案 B）
- 失败分支：302 到同一地址 + `?error=oidc_failed`（已敲定，决策点 4 关闭）

### 5. accounts/urls.py（追加）
三条路由，挂在现有 `/api` 前缀下。回调完整地址即
`http://192.168.199.123:9000/api/oidc/callback`，与 GitLab 应用
Redirect URI 逐字符一致（无尾斜杠，见决策点 1）。

## 关键决策点（需要你拍板）

1. **路由路径**：现状项目路由风格是**无尾斜杠**（`auth/login`）， mozilla-django-oidc 文档默认带斜杠。建议按项目风格用 `api/oidc/authenticate` 等；GitLab 应用里 Redirect URI 按 `http://192.168.199.123:9000/api/oidc/callback`（无尾斜杠）填写，逐字符一致即可。
2. ~~**User 模型**~~ **已敲定：选 A，自定义 User + `gitlab_sub` 字段**。
   新建 `accounts/models.py` 定义 `User(AbstractUser)`，加
   `gitlab_sub = CharField(max_length=255, unique=True, null=True, blank=True)`
   （null 允许账号密码创建的本地用户不绑 GitLab），settings.py 设
   `AUTH_USER_MODEL = 'accounts.User'`。
   **数据迁移说明**：现有 `auth_user` 表里的账号（内网管理员，量很小）
   需要搬进新表。项目尚早期无业务外键，是切 AUTH_USER_MODEL 的最佳时机，
   后期再切会痛苦得多。搬法二选一：SQL 直搬
   （`INSERT INTO accounts_user SELECT ... FROM auth_user`）或迁移脚本
   `RunPython`；账号极少时也可以切完后用 `createsuperuser` 重建。
3. **角色映射**：原方案需调 GitLab API，工作量大。实测发现 id_token 自带
   groups claim（主方案发现 1），**建议直接做**：代码只剩"claim -> is_staff /
   is_superuser"的纯映射逻辑，十几行，无 API 调用、无 session 存 token 的问题。
   保留一个开关，claim 缺失时不改用户现有权限即可。
4. ~~**登录失败跳转**~~ **已敲定**：成功/失败统一 302 到
   `http://192.168.199.123:9000/auth/redirect`，失败时带 `?error=oidc_failed`，
   错误展示由前端中转页负责（与前端方案 B 配套）。

## 不需要改的

- `LoginView` / `RefreshView` / `LogoutView` / `UserInfoView`：一行不动
- 前端 nginx 反代、cookie 机制：`path=/api/auth` 不受影响
- 数据库连接、中间件：SessionMiddleware 已就位，OIDC 依赖 session，无需新增
