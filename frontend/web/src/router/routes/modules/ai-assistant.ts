import type { RouteRecordRaw } from 'vue-router';

import { $t } from '#/locales';

/** AI 助手:对话式运维助手 */
const routes: RouteRecordRaw[] = [
  {
    name: 'AiAssistant',
    path: '/ai-assistant',
    component: () => import('#/views/ai-assistant/index.vue'),
    meta: {
      icon: 'lucide:bot',
      // 开启标签页缓存,切换路由时保留组件实例与进行中的 SSE 流,仅真正关闭标签时才卸载
      keepAlive: true,
      order: 0,
      title: $t('page.aiAssistant'),
    },
  },
];

export default routes;
