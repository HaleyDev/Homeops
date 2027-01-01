import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import AiAssistantView from '../index.vue';

const api = vi.hoisted(() => ({
  createSessionApi: vi.fn(),
  deleteSessionApi: vi.fn(),
  getSessionMessagesApi: vi.fn(),
  listSessionsApi: vi.fn(),
  sendChatStreamApi: vi.fn(),
}));

const listStub = vi.hoisted(() => ({
  instances: [] as Array<{
    props: { btnLoading: boolean; smoothScroll: boolean; virtual: boolean };
    scrollToBottom: ReturnType<typeof vi.fn>;
  }>,
}));

vi.mock('@vben/icons', () => ({
  IconifyIcon: { name: 'IconifyIcon', template: '<span />' },
}));
vi.mock('#/api/ai', () => api);
vi.mock('#/locales', () => ({ $t: (key: string) => key }));
vi.mock('#/adapter/naive', () => ({
  dialog: { warning: vi.fn() },
  message: { error: vi.fn(), success: vi.fn() },
}));
vi.mock('element-plus/theme-chalk/el-var.css', () => ({}));
vi.mock('element-plus/theme-chalk/dark/css-vars.css', () => ({}));
vi.mock('vue-element-plus-x', async () => {
  const { defineComponent, h } = await import('vue');
  return {
    BubbleList: defineComponent({
      name: 'BubbleList',
      props: {
        btnLoading: { type: Boolean, default: true },
        list: { type: Array, default: () => [] },
        smoothScroll: { type: Boolean, default: true },
        virtual: { type: Boolean, default: true },
        maxHeight: { type: String, default: '' },
      },
      setup(props, { expose, slots }) {
        const instance = {
          props,
          scrollToBottom: vi.fn(),
        };
        listStub.instances.push(instance);
        expose({ scrollToBottom: instance.scrollToBottom });
        return () =>
          h('div', { 'data-test': 'bubble-list' }, [
            ...props.list.map((item) => {
              const typedItem = item as { uiKey: string };
              return h(
                'div',
                { key: typedItem.uiKey, class: 'bubble-item' },
                slots.content?.({ item }),
              );
            }),
            slots.backToBottom?.({
              label: '回到底部',
              scrollToBottom: instance.scrollToBottom,
            }),
          ]);
      },
    }),
    Conversations: {
      name: 'Conversations',
      props: {
        active: [String, Number],
        items: { type: Array, default: () => [] },
      },
      emits: ['change', 'update:active'],
      template: `
        <div>
          <button
            v-for="item in items"
            :key="item.id"
            :data-session-id="item.id"
            class="session-btn"
            type="button"
            @click="$emit('change', item); $emit('update:active', item.id)"
          >{{ item.label }}</button>
        </div>
      `,
    },
    XSender: { name: 'XSender', template: '<div />' },
  };
});

enableAutoUnmount(afterEach);

const stubs = {
  AssistantMessageContent: {
    props: ['message', 'processExpanded'],
    template: '<div>{{ message.content }}</div>',
  },
  IconifyIcon: { template: '<span />' },
};

function makeHistory(prefix: string, count: number) {
  return Array.from({ length: count }, (_, index) => ({
    id: index + 1,
    role: index % 2 === 0 ? 'user' : 'assistant',
    content: `${prefix}-msg-${index}`,
  }));
}

async function settleDom() {
  await flushPromises();
  await new Promise((resolve) => setTimeout(resolve, 10));
  await flushPromises();
}

function getOnlyBubbleInstance() {
  const instance = listStub.instances[0];
  if (!instance) throw new Error('BubbleList stub was not mounted');
  return instance;
}

describe('ai assistant chat scroll position', () => {
  beforeEach(() => {
    listStub.instances.length = 0;
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) =>
      setTimeout(() => cb(performance.now()), 0),
    );
    vi.stubGlobal('cancelAnimationFrame', (id: number) => clearTimeout(id));

    api.listSessionsApi.mockResolvedValue([
      { session_id: 's1', title: '会话1', created_at: '', updated_at: '' },
      { session_id: 's2', title: '会话2', created_at: '', updated_at: '' },
    ]);
    api.getSessionMessagesApi.mockImplementation((id: string) =>
      Promise.resolve({
        session_id: id,
        title: id,
        messages: id === 's1' ? makeHistory('s1', 12) : makeHistory('s2', 3),
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  it('disables virtual scrolling, smooth scrolling and default spinner button on BubbleList', async () => {
    const wrapper = mount(AiAssistantView, { global: { stubs } });
    await settleDom();

    expect(wrapper.find('[data-test="bubble-list"]').exists()).toBe(true);
    const { props } = getOnlyBubbleInstance();
    expect(props.virtual).toBe(false);
    expect(props.smoothScroll).toBe(false);
    expect(props.btnLoading).toBe(false);
  });

  it('renders custom back-to-bottom button that scrolls without animation', async () => {
    const wrapper = mount(AiAssistantView, { global: { stubs } });
    await settleDom();

    const button = wrapper.find('.chat-back-to-bottom');
    expect(button.exists()).toBe(true);

    await button.trigger('click');
    expect(getOnlyBubbleInstance().scrollToBottom).toHaveBeenCalledWith(false);
  });

  it('scrolls to bottom after initial history loads', async () => {
    const wrapper = mount(AiAssistantView, { global: { stubs } });
    await settleDom();

    expect(wrapper.text()).toContain('s1-msg-11');
    expect(getOnlyBubbleInstance().scrollToBottom).toHaveBeenCalledWith(false);
  });

  it('scrolls to bottom when switching sessions with different lengths, including cached ones', async () => {
    const wrapper = mount(AiAssistantView, { global: { stubs } });
    await settleDom();

    const instance = getOnlyBubbleInstance();
    instance.scrollToBottom.mockClear();

    await wrapper.find('[data-session-id="s2"]').trigger('click');
    await settleDom();

    expect(wrapper.text()).toContain('s2-msg-2');
    expect(wrapper.text()).not.toContain('s1-msg-11');
    expect(instance.scrollToBottom).toHaveBeenCalledWith(false);

    instance.scrollToBottom.mockClear();
    await wrapper.find('[data-session-id="s1"]').trigger('click');
    await settleDom();

    expect(wrapper.text()).toContain('s1-msg-11');
    expect(instance.scrollToBottom).toHaveBeenCalledWith(false);
  });
});
