import { enableAutoUnmount, mount } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import HomeView from '../index.vue';
import { serviceItems } from '../services';
import dashboardRoutes from '../../../router/routes/modules/dashboard';

const openWindowMock = vi.hoisted(() => vi.fn());

vi.mock('@vben/utils', () => ({ openWindow: openWindowMock }));
vi.mock('../components/notification-panel.vue', () => ({
  default: {
    template: '<section data-testid="notification-panel-stub" />',
  },
}));
vi.mock('@vben/icons', () => ({
  IconifyIcon: { props: ['icon'], template: '<span class="icon-stub" />' },
}));
vi.mock('@vben/preferences', () => ({
  preferences: { app: { defaultAvatar: '/default-avatar.png' } },
}));
vi.mock('@vben/stores', () => ({
  useUserStore: () => ({
    userInfo: {
      avatar: '',
      realName: '张三',
      username: 'zhangsan',
    },
  }),
}));
vi.mock('@vben/common-ui', () => ({
  WorkbenchHeader: {
    name: 'WorkbenchHeader',
    template:
      '<header><slot name="title" /><slot name="description" /><slot name="actions">default-fake-actions</slot></header>',
  },
}));
vi.mock('#/locales', () => ({
  $t: (key: string, params?: Record<string, unknown>) =>
    params
      ? `${key}(${Object.values(params).join(',')})`
      : key,
}));

enableAutoUnmount(afterEach);

describe('首页精简工作台', () => {
  it('只渲染三个研发服务，并覆盖掉 WorkbenchHeader 默认假数据', () => {
    const wrapper = mount(HomeView);
    const cards = wrapper.findAll('[role="button"]');

    expect(cards).toHaveLength(3);
    expect(wrapper.text()).toContain('GitLab');
    expect(wrapper.text()).toContain('Harbor');
    expect(wrapper.text()).toContain('Headlamp');
    expect(wrapper.text()).toContain('张三');
    expect(wrapper.text()).not.toContain('default-fake-actions');
    expect(wrapper.text()).not.toContain('今日晴');
    expect(
      wrapper.find('[data-testid="notification-panel-stub"]').exists(),
    ).toBe(true);
  });

  it('点击卡片在新标签页打开对应服务地址', async () => {
    const wrapper = mount(HomeView);
    const cards = wrapper.findAll('[role="button"]');

    await cards[0]?.trigger('click');
    await cards[1]?.trigger('keydown.enter');

    expect(openWindowMock).toHaveBeenNthCalledWith(1, serviceItems[0]?.url, {
      target: '_blank',
    });
    expect(openWindowMock).toHaveBeenNthCalledWith(2, serviceItems[1]?.url, {
      target: '_blank',
    });
  });

  it('概览路由默认重定向到分析页，旧工作台地址隐藏重定向到首页', () => {
    const dashboard = dashboardRoutes[0];
    expect(dashboard?.redirect).toBe('/dashboard/analytics');
    const workspace = dashboard?.children?.find(
      (item) => item.path === 'workspace',
    );
    expect(workspace?.redirect).toBe('/home');
    expect(workspace?.meta?.hideInMenu).toBe(true);
  });
});
