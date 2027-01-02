<template>
  <BasicLayout
    :avatar
    :text="userStore.userInfo?.realName"
    @clear-preferences-and-logout="handleLogout"
    @logout="handleLogout"
  >
    <template #user-dropdown>
      <UserDropdown
        :avatar
        :menus
        :text="userStore.userInfo?.realName"
        description="ann.vben@gmail.com"
        tag-text="Pro"
        @clear-preferences-and-logout="handleLogout"
        @logout="handleLogout"
      />
    </template>
    <template #notification>
      <Notification
        :dot="showDot"
        :notifications="notifications"
        :show-clear="false"
        @make-all="handleMakeAll"
        @on-click="handleClick"
        @view-all="viewAll"
      >
        <template #content="{ item }">
          <span
            v-if="!item.isRead"
            class="bg-primary absolute top-2 right-2 size-2 rounded-sm"
          ></span>
          <span
            class="bg-primary/10 text-primary flex size-9 shrink-0 items-center justify-center rounded-full"
          >
            <IconifyIcon icon="lucide:bell" class="size-4" />
          </span>
          <div class="flex min-w-0 flex-1 flex-col gap-1 pr-3 leading-normal">
            <p class="text-foreground text-sm font-semibold">{{ item.title }}</p>
            <p class="text-muted-foreground my-0.5 line-clamp-2 text-xs">
              {{ item.message }}
            </p>
            <p class="text-muted-foreground text-xs">{{ item.date }}</p>
          </div>
        </template>
      </Notification>
    </template>
    <template #extra>
      <AuthenticationLoginExpiredModal
        v-model:open="accessStore.loginExpired"
        :avatar
      >
        <LoginForm />
      </AuthenticationLoginExpiredModal>
    </template>
    <template #lock-screen>
      <LockScreen :avatar @to-login="handleLogout" />
    </template>
  </BasicLayout>
</template>

<script lang="ts" setup>
import type { NotificationItem } from '@vben/layouts';

import { computed, onMounted, watch } from 'vue';
import { useRouter } from 'vue-router';

import { AuthenticationLoginExpiredModal } from '@vben/common-ui';
import { IconifyIcon } from '@vben/icons';
import { useWatermark } from '@vben/hooks';
import {
  BasicLayout,
  LockScreen,
  Notification,
  UserDropdown,
} from '@vben/layouts';
import { preferences, usePreferences } from '@vben/preferences';
import { useAccessStore, useUserStore } from '@vben/stores';

import { $t } from '#/locales';
import { useAuthStore } from '#/store';
import {
  formatNotificationTime,
  useNotificationStore,
} from '#/store/notification';
import LoginForm from '#/views/_core/authentication/login.vue';

const router = useRouter();
const userStore = useUserStore();
const authStore = useAuthStore();
const accessStore = useAccessStore();
const notificationStore = useNotificationStore();
const { destroyWatermark, updateWatermark } = useWatermark();
const { isDark } = usePreferences();

const notifications = computed<NotificationItem[]>(() =>
  notificationStore.unreadItems.map((item) => ({
    id: item.id,
    avatar: '',
    date: formatNotificationTime(item.created_at),
    isRead: item.status === 'read',
    message: item.content,
    title: item.title,
    link: item.link || undefined,
  })),
);
const showDot = computed(() => notificationStore.hasUnread);

const menus = computed(() => [
  {
    handler: () => {
      router.push({ name: 'Profile' });
    },
    icon: 'lucide:user',
    text: $t('page.auth.profile'),
  },
]);

const avatar = computed(() => {
  return userStore.userInfo?.avatar ?? preferences.app.defaultAvatar;
});

async function handleLogout() {
  await authStore.logout(false);
}

function handleMakeAll() {
  void notificationStore.markAllRead();
}

const viewAll = () => {
  void router.push('/home');
};

const handleClick = (item: NotificationItem) => {
  void notificationStore.markRead(Number(item.id));
  // 如果通知项有链接，点击时跳转
  if (item.link) {
    navigateTo(item.link, item.query, item.state);
  }
};

onMounted(() => {
  void notificationStore.load(20);
});

function navigateTo(
  link: string,
  query?: Record<string, any>,
  state?: Record<string, any>,
) {
  if (link.startsWith('http://') || link.startsWith('https://')) {
    // 外部链接，在新标签页打开
    window.open(link, '_blank');
  } else {
    // 内部路由链接，支持 query 参数和 state
    router.push({
      path: link,
      query: query || {},
      state,
    });
  }
}

watch(
  () => ({
    enable: preferences.app.watermark,
    content: preferences.app.watermarkContent,
    isDark: isDark.value,
  }),
  async ({ enable, content, isDark: isDarkValue }) => {
    if (enable) {
      const watermarkColor = isDarkValue
        ? 'rgba(255, 255, 255, 0.12)'
        : 'rgba(0, 0, 0, 0.12)';

      await updateWatermark({
        advancedStyle: {
          colorStops: [
            {
              color: watermarkColor,
              offset: 0,
            },
            {
              color: watermarkColor,
              offset: 1,
            },
          ],
          type: 'linear',
        },
        content:
          content ||
          `${userStore.userInfo?.username} - ${userStore.userInfo?.realName}`,
      });
    } else {
      destroyWatermark();
    }
  },
  {
    immediate: true,
  },
);
</script>
