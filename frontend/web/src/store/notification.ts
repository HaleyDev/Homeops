import type { SystemNotification } from '#/api/system-setting';

import { computed, ref } from 'vue';

import { defineStore } from 'pinia';

import {
  getSystemNotificationsApi,
  markAllNotificationsReadApi,
  markNotificationReadApi,
} from '#/api/system-setting';
import { $t } from '#/locales';

export function notificationTypeIcon(eventType: string): string {
  if (eventType.startsWith('memory.')) return 'lucide:brain';
  if (eventType.startsWith('knowledge.')) return 'lucide:book-open';
  return 'lucide:bell';
}

export function notificationTypeColor(eventType: string): string {
  if (eventType.startsWith('memory.')) return '#019680';
  if (eventType.startsWith('knowledge.')) return '#5ab1ef';
  return '#f0a020';
}

export function formatNotificationTime(iso: string): string {
  const date = new Date(iso);
  const timestamp = date.getTime();
  if (Number.isNaN(timestamp)) return '';

  const diffSeconds = Math.max(
    0,
    Math.floor((Date.now() - timestamp) / 1000),
  );
  if (diffSeconds < 60) return $t('page.home.timeJustNow');
  if (diffSeconds < 3600) {
    return $t('page.home.timeMinutesAgo', {
      count: Math.floor(diffSeconds / 60),
    });
  }
  if (diffSeconds < 86_400) {
    return $t('page.home.timeHoursAgo', {
      count: Math.floor(diffSeconds / 3600),
    });
  }
  const pad = (value: number) => String(value).padStart(2, '0');
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

export const useNotificationStore = defineStore(
  'system-notification',
  () => {
    const items = ref<SystemNotification[]>([]);
    const loading = ref(false);
    const failed = ref(false);
    let seq = 0;

    const unreadItems = computed(() =>
      items.value.filter((item) => item.status === 'unread'),
    );
    const hasUnread = computed(() => unreadItems.value.length > 0);

    async function load(limit = 20) {
      if (loading.value) return;
      const currentSeq = ++seq;
      loading.value = true;
      failed.value = false;
      try {
        const result = await getSystemNotificationsApi(limit);
        if (currentSeq === seq) {
          items.value = result.items ?? [];
        }
      } catch {
        if (currentSeq === seq) {
          failed.value = true;
        }
      } finally {
        if (currentSeq === seq) {
          loading.value = false;
        }
      }
    }

    async function markRead(id: number) {
      const target = items.value.find((item) => item.id === id);
      if (!target || target.status === 'read') return;
      target.status = 'read';
      try {
        await markNotificationReadApi(id);
      } catch {
        target.status = 'unread';
      }
    }

    async function markAllRead() {
      const previousUnread = items.value.filter(
        (item) => item.status === 'unread',
      );
      if (previousUnread.length === 0) return;
      for (const item of previousUnread) {
        item.status = 'read';
      }
      try {
        await markAllNotificationsReadApi();
      } catch {
        for (const item of previousUnread) {
          item.status = 'unread';
        }
      }
    }

    return {
      failed,
      hasUnread,
      items,
      load,
      loading,
      markAllRead,
      markRead,
      unreadItems,
    };
  },
);
