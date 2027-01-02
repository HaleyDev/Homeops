<template>
  <section class="card-box p-5">
    <p class="text-muted-foreground text-sm">{{ title }}</p>
    <template v-if="value !== null">
      <p class="mt-2 text-3xl font-semibold">{{ value }}</p>
      <p class="text-muted-foreground mt-3 text-xs">{{ subtitle }}</p>
    </template>
    <div v-else class="mt-3 min-h-16">
      <NSpin v-if="loading" size="small" />
      <div v-else-if="failed" class="flex flex-col items-start gap-2 text-sm">
        <span class="text-muted-foreground">
          {{ $t('page.dashboard.analyticsPage.loadFailed') }}
        </span>
        <NButton size="small" @click="emit('retry')">
          {{ $t('page.dashboard.analyticsPage.retry') }}
        </NButton>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { NButton, NSpin } from 'naive-ui';

import { $t } from '#/locales';

defineProps<{
  failed: boolean;
  loading: boolean;
  subtitle?: string;
  title: string;
  value: null | number | string;
}>();

const emit = defineEmits<{
  retry: [];
}>();
</script>
