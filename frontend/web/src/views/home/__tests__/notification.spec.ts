import type { SystemNotification } from '#/api/system-setting';

import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  formatNotificationTime,
  notificationTypeColor,
  notificationTypeIcon,
  useNotificationStore,
} from '#/store/notification';
import NotificationPanel from '../components/notification-panel.vue';

const getNotificationsMock = vi.hoisted(() => vi.fn());
const markReadApiMock = vi.hoisted(() => vi.fn());
const markAllReadApiMock = vi.hoisted(() => vi.fn());
const routerPushMock = vi.hoisted(() => vi.fn());

vi.mock('#/api/system-setting', () => ({
  getSystemNotificationsApi: getNotificationsMock,
  markNotificationReadApi: markReadApiMock,
  markAllNotificationsReadApi: markAllReadApiMock,
}));
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: routerPushMock }),
}));
vi.mock('@vben/icons', () => ({
  IconifyIcon: { props: ['icon'], template: '<span class="icon-stub" />' },
}));
vi.mock('#/locales', () => ({
  $t: (key: string, params?: Record<string, unknown>) =>
    params ? `${key}(${Object.values(params).join(',')})` : key,
}));

function makeNotification(
  id: number,
  overrides: Partial<SystemNotification> = {},
): SystemNotification {
  return {
    id,
    event_type: 'memory.created',
    status: 'unread',
    title: '记忆录入',
    content: `张三 录入了共享记忆「记忆 ${id}」`,
    actor: 1,
    actor_name: '张三',
    recipient_id: null,
    recipient_name: '',
    link: '/agent-center/memory',
    extra_data: {},
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

describe('消息通知 store 与首页面板', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.clearAllMocks();
    markReadApiMock.mockResolvedValue({});
    markAllReadApiMock.mockResolvedValue({ updated: 0 });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('加载通知并按 event_type 提供通用图标与颜色', async () => {
    getNotificationsMock.mockResolvedValue({
      items: [
        makeNotification(2, { event_type: 'knowledge.document_uploaded' }),
        makeNotification(1, { status: 'read' }),
      ],
    });
    const store = useNotificationStore();

    expect(store.hasUnread).toBe(false);
    await store.load(20);

    expect(getNotificationsMock).toHaveBeenCalledWith(20);
    expect(store.items).toHaveLength(2);
    expect(store.unreadItems.map((item) => item.id)).toEqual([2]);
    expect(store.hasUnread).toBe(true);
    expect(store.loading).toBe(false);
    expect(store.failed).toBe(false);
    expect(notificationTypeIcon('memory.created')).toBe('lucide:brain');
    expect(notificationTypeIcon('knowledge.document_uploaded')).toBe(
      'lucide:book-open',
    );
    expect(notificationTypeIcon('other.event')).toBe('lucide:bell');
    expect(notificationTypeColor('other.event')).toBe('#f0a020');
  });

  it('标记已读写入后端状态并从 unreadItems（顶栏铃铛数据源）移除', async () => {
    getNotificationsMock.mockResolvedValue({
      items: [makeNotification(10), makeNotification(5)],
    });
    const store = useNotificationStore();
    await store.load();

    await store.markRead(5);
    expect(markReadApiMock).toHaveBeenCalledWith(5);
    expect(store.unreadItems.map((item) => item.id)).toEqual([10]);
    expect(store.items).toHaveLength(2);
    expect(store.hasUnread).toBe(true);

    await store.markAllRead();
    expect(markAllReadApiMock).toHaveBeenCalledTimes(1);
    expect(store.unreadItems).toHaveLength(0);
    expect(store.hasUnread).toBe(false);
  });

  it('标记已读接口失败时回滚本地状态为未读', async () => {
    getNotificationsMock.mockResolvedValue({ items: [makeNotification(6)] });
    markReadApiMock.mockRejectedValueOnce(new Error('network error'));
    const store = useNotificationStore();
    await store.load();

    await store.markRead(6);
    expect(store.unreadItems).toHaveLength(1);
    expect(store.hasUnread).toBe(true);
  });

  it('加载失败进入失败态，可重试恢复', async () => {
    getNotificationsMock.mockRejectedValueOnce(new Error('network down'));
    const store = useNotificationStore();

    await store.load();
    expect(store.failed).toBe(true);
    expect(store.items).toHaveLength(0);

    getNotificationsMock.mockResolvedValueOnce({
      items: [makeNotification(3)],
    });
    await store.load();
    expect(store.failed).toBe(false);
    expect(store.items).toHaveLength(1);
  });

  it('相对时间格式化覆盖刚刚、分钟、小时与日期', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2027-01-02T12:00:00Z'));

    expect(formatNotificationTime('2027-01-02T11:59:40Z')).toBe(
      'page.home.timeJustNow',
    );
    expect(formatNotificationTime('2027-01-02T11:50:00Z')).toBe(
      'page.home.timeMinutesAgo(10)',
    );
    expect(formatNotificationTime('2027-01-02T09:00:00Z')).toBe(
      'page.home.timeHoursAgo(3)',
    );
    expect(formatNotificationTime('invalid')).toBe('');
  });

  it('面板展示状态标签，点击跳转并标记已读后更新为已读标签', async () => {
    getNotificationsMock.mockResolvedValue({
      items: [
        makeNotification(8, {
          event_type: 'knowledge.document_uploaded',
          title: '知识库录入',
          link: '/system-setting/knowledge-base',
        }),
      ],
    });

    const wrapper = mount(NotificationPanel);
    await flushPromises();

    const item = wrapper.find('[data-testid="notification-item-8"]');
    expect(item.exists()).toBe(true);
    expect(item.text()).toContain('知识库录入');
    expect(item.text()).toContain('page.home.notificationUnread');

    await item.trigger('click');
    await flushPromises();
    expect(routerPushMock).toHaveBeenCalledWith('/system-setting/knowledge-base');
    expect(markReadApiMock).toHaveBeenCalledWith(8);
    expect(wrapper.find('[data-testid="notification-item-8"]').text()).toContain(
      'page.home.notificationRead',
    );
  });

  it('定向通知展示仅发给接收人标识，广播通知不展示', async () => {
    getNotificationsMock.mockResolvedValue({
      items: [
        makeNotification(10, {
          recipient_id: 2,
          recipient_name: '李四',
        }),
        makeNotification(11),
      ],
    });

    const wrapper = mount(NotificationPanel);
    await flushPromises();

    expect(
      wrapper.find('[data-testid="notification-directed-10"]').text(),
    ).toContain('page.home.notificationDirectedTo(李四)');
    expect(
      wrapper.find('[data-testid="notification-directed-11"]').exists(),
    ).toBe(false);
  });

  it('面板处理空态与失败重试', async () => {
    getNotificationsMock.mockResolvedValueOnce({ items: [] });
    const wrapper = mount(NotificationPanel);
    await flushPromises();
    expect(wrapper.find('[data-testid="notification-empty"]').exists()).toBe(
      true,
    );

    getNotificationsMock.mockRejectedValueOnce(new Error('boom'));
    await wrapper.find('[data-testid="notification-refresh"]').trigger('click');
    await flushPromises();
    expect(wrapper.find('[data-testid="notification-failed"]').exists()).toBe(
      true,
    );

    getNotificationsMock.mockResolvedValueOnce({ items: [makeNotification(9)] });
    await wrapper
      .find('[data-testid="notification-failed"] button')
      .trigger('click');
    await flushPromises();
    expect(wrapper.find('[data-testid="notification-item-9"]').exists()).toBe(
      true,
    );
  });
});
