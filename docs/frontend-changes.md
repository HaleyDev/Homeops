# 前端改动清单（GitLab OIDC）

> 状态：讨论稿，未拍板不写代码。


## 先说结论

前端改动**也很小，但不是零**。原方案第九节"前端无需改动"有一处理解偏差，需要先澄清。

## 关键事实（读代码得出的）

1. **前端不会主动探测 refresh cookie**。`doRefreshToken` 只在「请求返回 401」时被触发
   （`preset-interceptors.ts`），应用启动 / 路由守卫里没有任何"检测 cookie 并刷新"的逻辑。
   实际流程是：没有 accessToken -> 路由守卫直接踢回登录页。
2. 所以 OIDC 回调写入 refresh cookie 后，**前端不会自动接管**——用户会停在登录页，
   cookie 在那里但没人用它。
3. `AuthenticationLogin` 组件自带 `third-party-login` 插槽（login.vue:170），
   加一个「使用 GitLab 登录」按钮非常容易，还可以先用
   `show-third-party-login` 开关控制显示。

## 改动总览

| # | 位置 | 类型 | 改动量 | 内容 |
|---|------|------|--------|------|
| 1 | 登录页 `login.vue` | 修改 | 约 +10 行 | 通过 `third-party-login` 插槽加 GitLab 按钮，普通 `<a href="/api/oidc/authenticate">`（相对路径，走 9000 同源反代，无需写完整域名） |
| 2 | 新增 `auth-redirect.vue` + 路由 | 新建 | 约 +50 行 | 回调中转页（方案 B，见下文），路由挂在 `core.ts` 的 `/auth` 下 |
| 3 | 错误提示 | 修改 | 几行 | 中转页/登录页读 `?error=` 展示 |

## 会话恢复：已选定方案 B（专用回调落地页）

**方案 A（弃）：登录页挂载时探测**
- `login.vue` 的 `onMounted` 里调一次 `/auth/refresh`（带 cookie），
  成功 -> 拿 accessToken -> 复用 `fetchUserInfo` 等现有逻辑跳首页
- 弃选原因：每个未登录用户打开登录页都多发一次 401 请求；且 cookie
  仍有效时用户想主动换账号会被自动跳走

**方案 B（选定）：专用回调落地页 `/auth/redirect`**

实现要点（已核对 Vben 路由机制）：

1. **新增页面** `views/_core/authentication/auth-redirect.vue`
   - UI：全屏 loading（"正在完成 GitLab 登录..."），复用 AuthPageLayout
2. **新增路由**：加在 `router/routes/core.ts` 的 `Authentication.children` 里，
   与 `login` 同级：`{ name: 'AuthRedirect', path: 'redirect', ... }`
   - `coreRoutes` 整树在路由守卫白名单里（`guard.ts:54`），天然免权限拦截，
     与 login/code-login 完全同模式，无需额外配置
3. **页面逻辑**（onMounted）：
   - URL 带 `?error=xxx` -> 跳登录页展示错误（GitLab 拒绝、code 过期等）
   - 否则调 `refreshTokenApi()`（cookie 自动携带）-> 成功：
     `setAccessToken` + `fetchUserInfo()` + 跳 `homePath`（'/home'）
   - refresh 失败(401) -> 跳登录页
4. **后端配合**（决策点 4 随之敲定）：
   - 登录成功：302 -> `http://192.168.199.123:9000/auth/redirect`
   - 登录失败：302 -> 同地址 + `?error=oidc_failed`（错误信息统一由前端展示）

**选 B 的理由**：职责单一（登录页保持纯粹）、无多余请求、错误处理空间大、
后续接入其他 OAuth 提供商时中转页可直接复用。

## 不需要改的

- `request.ts` / 拦截器 / `auth.ts` API 封装：一行不动
- `authStore.authLogin` 主流程：不动（OIDC 不走它，走 refresh 分支）
- nginx 反代配置：`/api/` 已覆盖 OIDC 路由
- 登出逻辑：现有 `logoutApi` 继续可用
