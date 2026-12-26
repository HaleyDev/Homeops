import type { RouteRecordRaw } from 'vue-router';

import { $t } from '#/locales';

/** 兼容旧 /skill-hub 链接，统一跳转到 Agent Center 下的 Skill Hub 子菜单。 */
const routes: RouteRecordRaw[] = [
  {
    path: '/skill-hub',
    redirect: '/agent-center/skill-hub',
    meta: {
      hideInMenu: true,
      title: $t('page.skillHub'),
    },
  },
];

export default routes;
