# 开发计划：账号权限体系与菜单权限（accounts-rbac）

| 项目 | 内容 |
| --- | --- |
| Feature ID | accounts-rbac |
| 所属模块 | 权限（backend/accounts + frontend 路由权限） |
| 状态 / 优先级 | 进行中 / P0 |
| 里程碑 | M2：2026-10-10 ~ 2026-11-14 |
| 涉及范围 | 后端鉴权与权限点、前端动态路由与按钮权限 |

## 关联设计文档

- [GitLab OIDC 接入计划](obsidian://open?vault=notes&file=homeops/accounts-auth/gitlab-oidc-plan)：现有用户身份来源与认证边界。
- [系统设置与 LLM 配置设计](obsidian://open?vault=notes&file=homeops/system-setting/system-setting-llm-config-design)：现有 `IsSuperuser` 管理接口的权限约束参考。
- 无独立 RBAC 设计稿，实施前需在本模块补充权限点清单并评审。

## 现在要做什么

把目前「仅超级管理员可用」的粗粒度管理权限，扩展为可分配的权限点体系，并打通后端接口校验与前端菜单/按钮显隐。

## 需要做哪些东西

1. **权限点清单**：按业务域梳理权限编码（如 knowledge / skill_hub / ai_review / system_setting 的 read、write、audit 等），明确超管兜底规则。
2. **模型与分配方式**：基于 Django 权限/组机制或独立角色表做轻量选型，避免首版引入复杂 ABAC；提供管理员分配入口。
3. **后端校验**：统一 DRF Permission 实现，替换散落的 `IsSuperuser`；越权返回标准错误结构。
4. **前端权限**：路由 meta 权限编码、动态菜单过滤、按钮级 `v-access` 控制；无权限路由的兜底页。
5. **测试**：后端越权用例、前端路由与按钮权限用例。

## 交付内容

- 权限点清单文档、权限模型与迁移、统一校验组件。
- 前端动态路由与按钮权限接入至少一个完整业务域作为样板。
- 越权访问测试通过，普通用户与超管行为可区分。

## 验收标准

- 非授权用户无法通过直接调用接口绕过页面限制。
- 菜单、路由、按钮三者权限表现一致。
