# 前端文件命名规范

> 适用范围:`frontend/` 下的所有代码(`frontend/web` 应用 + `frontend/packages` 框架包)。
> 基准:本仓库基于 Vben Admin 5.x,现有源码已 100% 采用下述风格,新代码必须延续,不做第二套标准。

---

## 一、总原则(一句话版)

1. **所有文件、目录一律 `kebab-case`**:小写字母 + 数字 + 短横线,如 `auth-redirect.vue`、`use-access.ts`。**禁止** PascalCase(`UserProfile.vue`)、camelCase(`userProfile.ts`)、下划线(`user_profile.ts`)、空格和中文字符。
2. **入口文件固定叫 `index.vue` / `index.ts`**,不做 `HomeView.vue`、`main-component.vue` 这类变体。
3. **名字要能表达"是什么"**,不用 `common`、`utils`、`temp`、`new`、`copy`、`test` 这种无信息量的词;同一目录内靠前缀区分归属,如 `analytics-trends.vue`、`analytics-visits.vue`。
4. **例外只有一个**:目录名 `_core`(下划线开头)表示框架级、不参与业务菜单排序的特殊视图目录,这是 Vben 的既定约定,保留。
5. 测试目录固定 `__tests__`(双下划线包夹),这也是约定俗成,不算违反第 1 条。

---

## 二、目录命名

| 目录 | 规则 | 示例(本仓库现状) |
|------|------|------|
| 一级业务目录 | 单数名词,kebab-case | `views/`、`api/`、`store/`、`router/`、`adapter/`、`layouts/`、`locales/` |
| 页面模块目录 | 按菜单/功能模块命名,一个路由模块一个目录 | `views/dashboard/`、`views/home/`、`views/_core/authentication/` |
| 页面子功能目录 | 模块下的子页面 | `views/dashboard/analytics/`、`views/dashboard/workspace/` |
| 组合式函数 | 放功能目录内,不单独建 `hooks/` 大杂烩;框架层才用 `composables/` | `packages/@core/composables/` |
| 测试 | `__tests__/` 与被测代码同目录 | `packages/@core/preferences/__tests__/` |

规则:

- 目录名用**单数**(`view` 不写 `views` 复数化模块名另说,顶层 `views/`、`locales/` 是 Vben 固定结构,保留原名)。
- 缩写小写:`api`、`ui`,不写 `API`、`UI`。
- 框架级、非路由页面的视图目录加 `_` 前缀:`views/_core/`。

---

## 三、按文件类型的命名规则

### 1. 页面视图(View)

- 每个页面目录的入口必须是 `index.vue`(路由 `component` 指向它)。
- 页面内拆出的局部组件与入口平级,以**页面名作前缀** + 短横线描述:

```
views/dashboard/analytics/
├── index.vue                 # 页面入口,路由指向这里
├── analytics-trends.vue      # 局部组件,带页面名前缀
├── analytics-visits.vue
├── analytics-visits-data.vue
└── analytics-visits-sales.vue
```

- 全局复用的"智能页面块"(带业务逻辑)放 `views` 模块目录下;纯展示组件禁止散落在 `views` 根目录。
- 框架级页面(登录、404 等)一律放 `views/_core/` 对应子目录,如 `views/_core/authentication/login.vue`。

### 2. 组件(Component)

- 文件名 `kebab-case.vue`,组件名用 **≥2 个单词**,避免和原生 HTML 标签冲突。
- 由多个文件组成一个组件时,建目录 + `index.vue` + `types.ts`,子部件放目录内:

```
ui-kit/popup-ui/src/modal/
├── index.ts          # 桶导出
├── modal.vue
├── modal-api.ts
├── use-modal.ts
└── modal.vine.ts     # (示意)子部件同前缀
```

- 组件目录内的一切文件都**共享同一前缀**(modal-xxx、use-xxx 属于该组件的放同一目录)。
- 组件在 `<script>` 里注册名用 PascalCase(`defineOptions({ name: 'AnalyticsTrends' })`),文件名保持 kebab-case,两者是同一事物的两种书写形式。

### 3. 组合式函数(Composable / Hook)

- 固定 `use-` 前缀 + kebab-case:`use-access.ts`、`use-tabbar.ts`、`use-tiptap-toolbar.ts`。
- 一个 `use-xxx.ts` 只导出**一个** `useXxx()` 函数,函数名 = 文件名去掉短横线的 camelCase(`use-access.ts` → `useAccess()`)。
- 只被某个组件使用的 composable 放该组件目录内(`content/use-content-spinner.ts`);被多处用的上提到模块目录或 `packages/effects/hooks`。

### 4. API 模块

- 位置 `src/api/`,按域分层:框架层 API 放 `api/core/`,业务 API 按后端域建目录(如 `api/ops/`)。
- 文件名 = 后端资源域名的单数/惯用形式,kebab-case:`auth.ts`、`menu.ts`、`user.ts`。
- 每个 API 目录一个 `index.ts` 桶导出,禁止从深层路径直接 import。
- 导出的 API 函数名带 `Api` 后缀:`refreshTokenApi()`、`getMenuListApi()`,这个约定保持不变。

### 5. Store(状态)

- 应用层在 `src/store/`(单数,Vben 应用层固定结构),一个模块一个文件:`store/auth.ts`。
- 导出的 store 用 `useXxxStore()` 命名,文件名对应:`store/auth.ts` → `useAuthStore()`。
- 注意区分:`packages/stores`(框架层,复数)是 Vben 既定结构,不改;应用层一律 `store/`。

### 6. 路由

- 路由模块:`src/router/routes/modules/<模块名>.ts`,一个业务模块一个文件:`dashboard.ts`、`home.ts`、`profile.ts`。
- 框架路由:`routes/core.ts`。守卫、访问控制:`router/guard.ts`、`router/access.ts`。
- 路由 `name` 用 **PascalCase** 且全局唯一:`name: 'AuthRedirect'`;`path` 用 kebab-case:`path: 'auth-redirect'`(多词路径必须短横线)。

### 7. 类型(Types)

- 模块内的类型放该模块 `types.ts`(如 `plugins/src/tiptap/types.ts`);全局公共类型放 `packages/types` 包,按域拆文件:`packages/types/src/user.ts`。
- 环境声明用 `.d.ts` 且 kebab-case。接口/类型名 PascalCase,不加 `I` 前缀:`UserInfo`,不是 `IUserInfo`。

### 8. 常量

- 应用层模块内常量放该模块 `constants.ts`;跨包共享放 `packages/constants` 包。
- 导出常量名 `UPPER_SNAKE_CASE`:`DEFAULT_HOME_PATH`。枚举 PascalCase 单数:`enum MenuTypeEnum`。

### 9. 国际化(i18n)

- 语言文件:`src/locales/langs/<语言>/<命名空间>.json`,如 `langs/zh-CN/authentication.json`。
- 命名空间 = 页面/模块的 kebab-case 名,与视图目录名对应;新增页面必须同步新增对应 JSON,不往 `page.json` 里无限堆。

### 10. 适配器(Adapter)

- UI 库适配放 `src/adapter/`:表单 `adapter/form.ts`、表格 `adapter/vxe-table.ts`、组件注册 `adapter/component/index.ts`、按 UI 库命名 `adapter/naive.ts`。
- 业务里禁用原始 UI 库组件,统一走 adapter,所以 adapter 文件名保持与封装对象一一对应。

### 11. 服务层(Services)

- 页面级的纯前端数据加工放页面目录 `services.ts`(如 `views/home/services.ts`);只有确实存在独立服务逻辑时才建,不强制。

### 12. 测试

- 目录 `__tests__/`,文件名 = 被测文件名 + `.test`:`use-access.ts` → `__tests__/use-access.test.ts`。e2e 用 `.spec.ts` 区分。

### 13. 样式

- 优先 Tailwind 工具类,不新建样式文件;确需自定义 CSS 时,类名 kebab-case,自定义类加业务前缀(如 `.ops-xxx`)避免冲突。
- 全局样式按 `packages/styles` 既有结构走,不新建平行体系。

---

## 四、在代码内的命名(简表)

| 对象 | 风格 | 示例 |
|------|------|------|
| 变量/函数 | camelCase | `getUserInfo` |
| 常量 | UPPER_SNAKE_CASE | `DEFAULT_HOME_PATH` |
| 组件/类/类型/枚举 | PascalCase | `AnalyticsTrends`、`UserInfo` |
| 私有约定 | 无 `_` 前缀惯例,用 TS 的 `private`/`#` | — |
| 布尔 | `is/has/should/can` 开头 | `isMobile` |
| 事件回调 | `handleXxx` / `onXxx` | `handleSubmit` |
| 异步 API 函数 | 动词 + `Api` 后缀 | `getMenuListApi` |

---

## 五、反例清单(CR 时直接打回)

| ❌ 禁止 | ✅ 应为 |
|---------|---------|
| `UserProfile.vue` / `userProfile.vue` | `user-profile.vue`(入口则 `index.vue`) |
| `getUserInfo.ts`(工具函数文件) | 按内容归位:API 进 `api/`,hook 进 `use-get-user-info.ts` |
| `utils2.ts`、`newLogin.vue`、`login - 副本.vue` | 直接删除或语义化命名 |
| `views/login.vue`(页面直接建文件) | `views/login/index.vue` |
| 页面内子组件 `component1.vue` | `analytics-trends.vue` 这类带前缀语义名 |
| `HomeApi.ts` 混在 views 里 | `api/home/index.ts` |
| 多词路由 path 写驼峰 `path: 'authRedirect'` | `path: 'auth-redirect'` |
| 中文/空格/大写目录 `视图/`, `My Page/` | `my-page/` |
| 往 `page.json` 无限塞新页面的文案 | 新建 `<module>.json` 命名空间 |

---

## 六、落地执行

1. **评审基准**:CR 与新建文件按本文档执行;存量代码已全部合规,无需迁移。
2. **工具兜底(建议下一步)**:
   - 在 `@vben/eslint-config` / `oxlint-config` 加 `vue/component-name-in-template-casing: PascalCase`、`filenames/match-regex`(`^[a-z0-9]+(-[a-z0-9]+)*$`)、`import/group` 等规则,把人工约定变成机器检查;
   - `.gitignore`/`.gitattributes` 已就位,无需改动。
3. **新增模块的固定动作**:建 `views/<module>/index.vue` + `router/routes/modules/<module>.ts` + `api/<module>/index.ts` + `locales/langs/{zh-CN,en-US}/<module>.json` 四件套,命名互相呼应。

> 文档位置:`docs/frontend-naming-convention.md`。规则若与 Vben 上游升级冲突,以上游新约定为准并回改本文档。
