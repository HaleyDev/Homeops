<template>
  <EchartsUI ref="chartRef" height="300px" />
</template>

<script setup lang="ts">
import type { EchartsUIType } from '@vben/plugins/echarts';

import type { CodeReviewOverviewStats } from '#/api/system-setting';

import { onMounted, ref, watch } from 'vue';

import { EchartsUI, useEcharts } from '@vben/plugins/echarts';

import { $t } from '#/locales';

const props = defineProps<{
  statusCounts: CodeReviewOverviewStats['status_counts'];
}>();

const chartRef = ref<EchartsUIType>();
const { renderEcharts } = useEcharts(chartRef);

type ChartOption = Parameters<typeof renderEcharts>[0];

function buildOption(): ChartOption {
  const counts = props.statusCounts;
  return {
    legend: {
      bottom: 0,
      type: 'scroll',
    },
    series: [
      {
        data: [
          {
            itemStyle: { color: '#f0a020' },
            name: $t('page.aiCodeReviewPage.status.pending'),
            value: counts.PENDING,
          },
          {
            itemStyle: { color: '#5ab1ef' },
            name: $t('page.aiCodeReviewPage.status.running'),
            value: counts.RUNNING,
          },
          {
            itemStyle: { color: '#019680' },
            name: $t('page.aiCodeReviewPage.status.succeeded'),
            value: counts.SUCCEEDED,
          },
          {
            itemStyle: { color: '#e4735a' },
            name: $t('page.aiCodeReviewPage.status.failed'),
            value: counts.FAILED,
          },
          {
            itemStyle: { color: '#909399' },
            name: $t('page.aiCodeReviewPage.status.cancelled'),
            value: counts.CANCELLED,
          },
        ],
        label: { show: false },
        radius: ['45%', '70%'],
        type: 'pie',
      },
    ],
    tooltip: { trigger: 'item' },
  };
}

onMounted(() => {
  renderEcharts(buildOption());
});

watch(
  () => props.statusCounts,
  () => {
    renderEcharts(buildOption());
  },
  { deep: true },
);
</script>
