<template>
  <EchartsUI ref="chartRef" height="300px" />
</template>

<script setup lang="ts">
import type { EchartsUIType } from '@vben/plugins/echarts';

import type { KnowledgeOverviewStats } from '#/api/system-setting';

import { onMounted, ref, watch } from 'vue';

import { EchartsUI, useEcharts } from '@vben/plugins/echarts';

import { $t } from '#/locales';

const props = defineProps<{
  statusCounts: KnowledgeOverviewStats['status_counts'];
}>();

const chartRef = ref<EchartsUIType>();
const { renderEcharts } = useEcharts(chartRef);

type ChartOption = Parameters<typeof renderEcharts>[0];

function buildOption(): ChartOption {
  const counts = props.statusCounts;
  const entries = [
    {
      color: '#5ab1ef',
      name: $t('page.dashboard.analyticsPage.docReady'),
      value: counts.ready,
    },
    {
      color: '#f0a020',
      name: $t('page.dashboard.analyticsPage.docUploaded'),
      value: counts.uploaded,
    },
    {
      color: '#019680',
      name: $t('page.dashboard.analyticsPage.docProcessing'),
      value: counts.processing,
    },
    {
      color: '#e4735a',
      name: $t('page.dashboard.analyticsPage.docFailed'),
      value: counts.failed,
    },
    {
      color: '#909399',
      name: $t('page.dashboard.analyticsPage.docDeleting'),
      value: counts.deleting,
    },
  ].filter((item) => item.value > 0);

  return {
    legend: { bottom: 0, type: 'scroll' },
    series: [
      {
        data: entries.map((item) => ({
          itemStyle: { color: item.color },
          name: item.name,
          value: item.value,
        })),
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
