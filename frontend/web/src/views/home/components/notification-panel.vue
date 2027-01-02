<template>
  <section class="card-box p-5" data-testid="home-notification-panel">
    <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="text-lg font-semibold">
          {{ $t('page.home.notificationTitle') }}
        </h2>
        <p class="text-muted-foreground mt-1 text-sm">
          {{ $t('page.home.notificationDescription') }}
        </p>
      </div>
      <NButton
        size="small"
        :loading="store.loading"
        data-testid="notification-refresh"
        @click="store.load(20)"
      >
        {{ $t('page.dashboard.analyticsPage.refresh') }}
      </NButton>
    </div>

    <div
      v-if="store.failed && store.items.length === 0"
      class="flex h-32 flex-col items-center justify-center gap-2 text-sm"
      data-testid="notification-failed"
    >
      <span class="text-muted-foreground">
        {{ $t('page.dashboard.analyticsPage.loadFailed') }}
      </span>
      <NButton size="small" @click="store.load(20)">
        {{ $t('page.dashboard.analyticsPage.retry') }}
      </NButton>
    </div>
    <div
      v-else-if="store.loading && store.items.length === 0"
      class="flex h-32 items-center justify-center"
      data-testid="notification-loading"
    >
      <NSpin size="large" />
    </div>
    <div
      v-else-if="store.items.length === 0"
      class="flex h-32 items-center justify-center"
      data-testid="notification-empty"
    >
      <NEmpty :description="$t('page.home.notificationEmpty')" />
    </div>
    <ul v-else class="divide-border max-h-80 divide-y overflow-y-auto">
      <li
        v-for="item in store.items"
        :key="item.id"
        class="flex items-start gap-3 py-3 transition-colors first:pt-0 last:pb-0"
        :class="item.link ? 'hover:bg-accent cursor-pointer rounded-lg px-2' : ''"
        :data-testid="`notification-item-${item.id}`"
        @click="openNotification(item)"
      >
        <span
          class="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg"
          :style="{
            backgroundColor: `${notificationTypeColor(item.event_type)}1a`,
            color: notificationTypeColor(item.event_type),
          }"
        >
          <IconifyIcon :icon="notificationTypeIcon(item.event_type)" class="size-5" />
        </span>
        <div class="min-w-0 flex-1">
          <div class="flex items-center justify-between gap-3">
            <div class="flex min-w-0 items-center gap-2">
              <p class="truncate text-sm font-medium">{{ item.title }}</p>
              <span
                class="shrink-0 rounded px-1.5 py-0.5 text-xs"
                :class="
                  item.status === 'unread'
                    ? 'bg-primary/10 text-primary'
                    : 'bg-muted text-muted-foreground'
                "
              >
                {{
                  item.status === 'unread'
                    ? $t('page.home.notificationUnread')
                    : $t('page.home.notificationRead')
                }}
              </span>
              <span
                v-if="item.recipient_id !== null"
                class="bg-muted text-muted-foreground shrink-0 rounded px-1.5 py-0.5 text-xs"
                :data-testid="`notification-directed-${item.id}`"
              >
                {{
                  $t('page.home.notificationDirectedTo', {
                    name: item.recipient_name,
                  })
                }}
              </span>
            </div>
            <span class="text-muted-foreground shrink-0 text-xs">
              {{ formatNotificationTime(item.created_at) }}
            </span>
          </div>
          <p class="text-muted-foreground mt-1 line-clamp-2 text-sm">
            {{ item.content }}
          </p>
        </div>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import type { SystemNotification } from '#/api/system-setting';

import { onMounted } from 'vue';
import { useRouter } from 'vue-router';

import { IconifyIcon } from '@vben/icons';

import { NButton, NEmpty, NSpin } from 'naive-ui';

import { $t } from '#/locales';
import {
  formatNotificationTime,
  notificationTypeColor,
  notificationTypeIcon,
  useNotificationStore,
} from '#/store/notification';

const store = useNotificationStore();
const router = useRouter();

function openNotification(item: SystemNotification) {
  void store.markRead(item.id);
  if (item.link) {
    void router.push(item.link);
  }
}

onMounted(() => {
  void store.load(20);
});
</script>
