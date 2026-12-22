import type { RouteRecordRaw } from 'vue-router';

import { $t } from '#/locales';

/** CI 中心：展示持续集成相关的 AI 任务。 */
const routes: RouteRecordRaw[] = [
  {
    name: 'CiCenter',
    path: '/ci-center',
    redirect: '/ci-center/ai-code-review',
    meta: {
      icon: 'lucide:git-branch',
      order: 10,
      title: $t('page.ciCenter'),
    },
    children: [
      {
        name: 'AiCodeReview',
        path: 'ai-code-review',
        component: () => import('#/views/ci-center/ai-code-review/index.vue'),
        meta: {
          icon: 'lucide:scan-search',
          title: $t('page.aiCodeReview'),
        },
      },
    ],
  },
];

export default routes;
