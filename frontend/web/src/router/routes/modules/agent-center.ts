import type { RouteRecordRaw } from 'vue-router';

import { $t } from '#/locales';

/**
 * Agent Center：聚合 MCP Hub 与 Skill Hub。
 * 父菜单不设 authority，由子菜单各自控制权限（MCP 仅超管，Skill Hub 所有登录用户可访问）。
 */
const routes: RouteRecordRaw[] = [
  {
    name: 'AgentCenter',
    path: '/agent-center',
    redirect: '/agent-center/mcp',
    meta: {
      icon: 'lucide:bot',
      order: 20,
      title: $t('page.agentCenter.title'),
    },
    children: [
      {
        name: 'AgentCenterMcp',
        path: 'mcp',
        component: () => import('#/views/agent-center/mcp/index.vue'),
        meta: {
          authority: ['super'],
          icon: 'lucide:plug-zap',
          title: $t('page.agentCenter.mcp.title'),
        },
      },
      {
        name: 'SkillHub',
        path: 'skill-hub',
        component: () => import('#/views/skill-hub/index.vue'),
        meta: {
          icon: 'lucide:package-open',
          title: $t('page.skillHub'),
        },
      },
      {
        name: 'SharedMemory',
        path: 'memory',
        component: () => import('#/views/memory/index.vue'),
        meta: {
          icon: 'lucide:brain',
          title: $t('page.memory.title'),
        },
      },
    ],
  },
];

export default routes;
