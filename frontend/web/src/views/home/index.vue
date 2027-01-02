<template>
  <div class="p-5">
    <WorkbenchHeader
      :avatar="userStore.userInfo?.avatar || preferences.app.defaultAvatar"
    >
      <template #title>
        {{
          $t('page.home.greetingTitle', {
            greeting: greetingText,
            name: displayName,
          })
        }}
      </template>
      <template #description>
        {{ $t('page.home.welcomeDescription') }}
      </template>
      <template #actions>
        <div class="mr-4 flex flex-col justify-center text-right md:mr-6">
          <span class="text-muted-foreground text-sm">
            {{ $t('page.home.todayLabel') }}
          </span>
          <span class="text-xl font-semibold">{{ todayText }}</span>
        </div>
      </template>
    </WorkbenchHeader>

    <div class="card-box mt-5 p-5">
      <div class="mb-5">
        <h2 class="text-lg font-semibold">
          {{ $t('page.home.serviceSectionTitle') }}
        </h2>
        <p class="text-muted-foreground mt-1 text-sm">
          {{ $t('page.home.serviceSectionDescription') }}
        </p>
      </div>

      <div
        class="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3"
        data-testid="service-grid"
      >
        <div
          v-for="item in serviceItems"
          :key="item.title"
          role="button"
          tabindex="0"
          :aria-label="$t('page.home.openService', { name: item.title })"
          class="border-border bg-background/60 group relative flex cursor-pointer flex-col rounded-xl border p-5 transition-all select-none hover:-translate-y-0.5 hover:shadow-md focus-visible:ring-primary focus-visible:ring-2 focus-visible:outline-none"
          @click="openService(item.url)"
          @keydown.enter="openService(item.url)"
        >
          <div class="flex items-center gap-4">
            <div
              class="flex size-12 shrink-0 items-center justify-center rounded-lg"
              :style="{ backgroundColor: `${item.color}1a` }"
            >
              <IconifyIcon
                :color="item.color"
                :icon="item.icon"
                class="size-7 transition-transform duration-300 group-hover:scale-110"
              />
            </div>
            <div class="min-w-0">
              <h3 class="text-base font-semibold">{{ item.title }}</h3>
              <p class="text-muted-foreground mt-0.5 text-sm">
                {{ $t(item.descriptionKey) }}
              </p>
            </div>
            <IconifyIcon
              class="text-muted-foreground group-hover:text-primary ml-auto size-4 shrink-0 transition-all"
              icon="lucide:arrow-up-right"
            />
          </div>
          <div class="border-border mt-4 flex items-center border-t pt-3">
            <span
              class="bg-muted text-muted-foreground rounded-full px-2.5 py-0.5 text-xs"
            >
              {{ $t(item.categoryKey) }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <NotificationPanel class="mt-5" />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';

import { WorkbenchHeader } from '@vben/common-ui';
import { IconifyIcon } from '@vben/icons';
import { preferences } from '@vben/preferences';
import { useUserStore } from '@vben/stores';
import { openWindow } from '@vben/utils';

import { $t } from '#/locales';

import NotificationPanel from './components/notification-panel.vue';
import { serviceItems } from './services';

const userStore = useUserStore();

const greetingText = computed(() => {
  const hour = new Date().getHours();
  if (hour < 12) return $t('page.home.greetingMorning');
  if (hour < 18) return $t('page.home.greetingAfternoon');
  return $t('page.home.greetingEvening');
});

const displayName = computed(
  () =>
    userStore.userInfo?.realName ||
    userStore.userInfo?.username ||
    $t('page.home.defaultGreetingName'),
);

const todayText = computed(() =>
  new Intl.DateTimeFormat(undefined, {
    day: 'numeric',
    month: 'long',
    weekday: 'long',
  }).format(new Date()),
);

/** 点击卡片：新标签页打开对应服务（管理台本身留在当前页） */
function openService(url: string) {
  openWindow(url, { target: '_blank' });
}
</script>
