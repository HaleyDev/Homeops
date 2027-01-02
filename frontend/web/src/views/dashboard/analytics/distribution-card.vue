<template>
  <section class="card-box p-5">
    <h3 class="text-base font-semibold">{{ title }}</h3>
    <div class="mt-4 flex min-h-[300px] items-center justify-center">
      <NSpin v-if="loading && !hasData" size="large" />
      <div
        v-else-if="failed && !hasData"
        class="flex flex-col items-center gap-2 text-sm"
      >
        <span class="text-muted-foreground">
          {{ $t('page.dashboard.analyticsPage.loadFailed') }}
        </span>
        <NButton size="small" @click="emit('retry')">
          {{ $t('page.dashboard.analyticsPage.retry') }}
        </NButton>
      </div>
      <div v-else-if="hasData" class="w-full">
        <slot></slot>
      </div>
      <NEmpty
        v-else
        :description="$t('page.dashboard.analyticsPage.empty')"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import { NButton, NEmpty, NSpin } from 'naive-ui';

import { $t } from '#/locales';

defineProps<{
  failed: boolean;
  hasData: boolean;
  loading: boolean;
  title: string;
}>();

const emit = defineEmits<{
  retry: [];
}>();
</script>
