<template>
  <NDataTable
    size="small"
    :columns="columns"
    :data="runs"
    :loading="loading"
    :row-key="(row: CodeReviewRun) => row.id"
    :scroll-x="960"
  >
    <template #empty>
      <NEmpty :description="$t('page.aiCodeReviewPage.empty')" />
    </template>
  </NDataTable>
</template>

<script setup lang="ts">
import type { DataTableColumns, TagProps } from 'naive-ui';

import type { CodeReviewRun, CodeReviewRunStatus } from '#/api/ai-review';

import { computed, h } from 'vue';

import { NButton, NDataTable, NEmpty, NTag } from 'naive-ui';

import { $t } from '#/locales';

defineProps<{
  loading: boolean;
  runs: CodeReviewRun[];
}>();

const emit = defineEmits<{
  'view-result': [run: CodeReviewRun];
}>();

const statusTagTypes: Record<CodeReviewRunStatus, TagProps['type']> = {
  CANCELLED: 'default',
  FAILED: 'error',
  PENDING: 'warning',
  RUNNING: 'info',
  SUCCEEDED: 'success',
};

const columns = computed<DataTableColumns<CodeReviewRun>>(() => [
  {
    key: 'id',
    title: $t('page.aiCodeReviewPage.columns.id'),
    width: 80,
  },
  {
    key: 'status',
    title: $t('page.aiCodeReviewPage.columns.status'),
    width: 100,
    render: (row) =>
      h(
        NTag,
        {
          bordered: false,
          size: 'small',
          type: statusTagTypes[row.status],
        },
        {
          default: () =>
            $t(`page.aiCodeReviewPage.status.${row.status.toLowerCase()}`),
        },
      ),
  },
  {
    key: 'skills',
    title: $t('page.aiCodeReviewPage.skillsColumn'),
    width: 200,
    render: (row) => {
      if (!row.skills || row.skills.length === 0) return '—';
      return h(
        'div',
        { class: 'flex flex-wrap gap-1' },
        row.skills.map((skill) =>
          h(
            NTag,
            { key: `${skill.name}@${skill.version}`, size: 'small', bordered: false },
            { default: () => `${skill.name}@${skill.version}` },
          ),
        ),
      );
    },
  },
  {
    key: 'error_message',
    title: $t('page.aiCodeReviewPage.columns.errorMessage'),
    ellipsis: { tooltip: true },
    width: 120,
    render: (row) => row.error_message || '—',
  },
  {
    key: 'created_at',
    title: $t('page.aiCodeReviewPage.columns.createdAt'),
    width: 140,
    render: (row) => renderTime(row.created_at),
  },
  {
    key: 'finished_at',
    title: $t('page.aiCodeReviewPage.columns.finishedAt'),
    width: 140,
    render: (row) => renderTime(row.finished_at),
  },
  {
    key: 'result',
    title: $t('page.aiCodeReviewPage.columns.result'),
    align: 'center',
    fixed: 'right',
    width: 140,
    render: (row) => {
      if (row.status !== 'SUCCEEDED') return null;
      return h(
        NButton,
        {
          size: 'small',
          text: true,
          type: 'primary',
          onClick: () => emit('view-result', row),
        },
        { default: () => $t('page.aiCodeReviewPage.viewResult') },
      );
    },
  },
]);

function renderTime(value: null | string) {
  return h(
    'span',
    { class: 'whitespace-nowrap font-mono text-xs' },
    formatTime(value),
  );
}

function formatTime(value: null | string) {
  if (!value) return '—';
  const date = new Date(value);
  const pad = (unit: number) => String(unit).padStart(2, '0');
  const day = `${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  const time = `${pad(date.getHours())}:${pad(date.getMinutes())}`;
  return `${day} ${time}`;
}
</script>
