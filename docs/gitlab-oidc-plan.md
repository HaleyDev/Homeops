# GitLab OIDC 登录接入方案

> 状态：讨论稿（未拍板，不改代码）
> 日期：2026-08-29

## 〇、部署环境实测确认（2026-08-29）

GitLab 实例：`http://192.168.199.123:9090`，发现端点已验证可访问，
真实端点如下（与原方案假设完全一致，无需调整）：

| 配置项 | 实际值 |
|--------|--------|
| authorization_endpoint | `http://192.168.199.123:9090/oauth/authorize` |
| token_endpoint | `http://192.168.199.123:9090/oauth/token` |
| userinfo_endpoint | `http://192.168.199.123:9090/oauth/userinfo` |
| jwks_uri | `http://192.168.199.123:9090/oauth/discovery/keys` |
| 签名算法 | RS256（确认支持） |
| scopes | `openid` `profile` `email` `read_api` 均支持 |

**发现 1：groups claim 直接内置**。GitLab 的 claims_supported 里包含
`groups`、`groups_direct`，以及 `groups/owner`、`groups/maintainer`、
`groups/developer` 三个角色 claim。这意味着**角色映射可能不需要调
GitLab API**--直接从 id_token 的 claim 里读群组信息即可，原方案第五节
`_assign_roles` 的 API 调用逻辑有机会大幅简化（待实测验证 claim 是否
真的返回，可能受群组隐私设置影响）。

**发现 2：回调地址走 9000 反代，同源问题自动消失**。前端 nginx
（:9000）已把 `/api/` 反代到后端。如果 Redirect URI 填
`http://192.168.199.123:9000/api/oidc/callback`，整个 OIDC 流程都走
前端域名：GitLab 302 回 9000 -> nginx 转发后端 -> 后端写的 refresh
cookie 天然属于 `192.168.199.123` -> 前端调 `/api/auth/refresh` 自动
携带 cookie。**原方案第十节的跨域检查清单可以整个划掉，无需配置
cookie Domain / CORS。**

**发现 3：HTTP 明文内网部署**。当前 cookie 无 `secure` 标志（与现状
一致），HTTP 下可正常工作，内网可接受。

## 一、GitLab 侧准备工作（人工操作，按实测环境落实）

在 `http://192.168.199.123:9090/oauth/applications` 创建实例级应用：

| 配置项 | 填写值 | 说明 |
|--------|--------|------|
| Name | `HomeOps` | 随意 |
| Redirect URI | `http://192.168.199.123:9000/api/oidc/callback` | 走 9000 反代，与前端同源（见发现 2）；与代码路由逐字符一致 |
| Confidential | 勾选 | 后端服务可安全保管 secret |
| Scopes | `openid` `profile` `email` `read_api` | `read_api` 供 groups claim / 后续 API 调用用 |

保存后立即记录 `Application ID`（client_id）与 `Secret`（client_secret，仅显示一次）。

发现端点已实测可访问，四个 OIDC_OP_* 端点见第〇节表格，无需再核对。

## 二、现状分析（基于当前代码）

### 当前认证链路

| 项目 | 现状 |
|------|------|
| 登录接口 | `POST /api/auth/login`（`accounts/views.py` 的 `LoginView`） |
| Token 签发 | `RefreshToken.for_user(user)`，SimpleJWT |
| accessToken | 响应体返回，前端存内存，`Authorization: Bearer` |
| refresh_token | HttpOnly Cookie `homeops_refresh_token`，`path=/api/auth`，`SameSite=Lax` |
| 部署拓扑 | 前端 nginx（:9000）反代 `/api/` 到后端（:8000），**同一域名**访问 |

### 对方案有直接影响的事实

1. **URL 前缀是 `/api`**：方案里写的 `/oidc/authenticate/` 实际落地应为
   `/api/oidc/authenticate/`（或单独挂在根路径，见后文路由讨论）。
2. **cookie 依赖 path=/api/auth**：`set_refresh_cookie` 只在 `/api/auth` 路径发送。
   OIDC 回调如果不在 `/api/auth` 下，写 cookie 没问题（写不受 path 限制），但后续
   `/api/auth/refresh` 能正常读到，这点是通的，无需改。
3. **User 模型**：当前用的是默认 `auth_user`，无自定义 User，方案里的
   `gitlab_sub` 字段需要新增迁移（或者先不加字段，用 username 映射，见讨论）。
4. **依赖**：`requirements.txt` 目前没有 `mozilla-django-oidc`，需新增。
5. **会话中间件已就位**：`SessionMiddleware`、`AuthenticationMiddleware` 都在，
   mozilla-django-oidc 依赖 session，这块不用动。
