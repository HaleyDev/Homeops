<template>
  <EchartsUI ref="chartRef" height="320px" />
</template>

<script setup lang="ts">
import type { EchartsUIType } from '@vben/plugins/echarts';

import type { CodeReviewTrendItem } from '#/api/system-setting';

import { onMounted, ref, watch } from 'vue';

import { EchartsUI, useEcharts } from '@vben/plugins/echarts';

import { $t } from '#/locales';

const props = defineProps<{
  trend: CodeReviewTrendItem[];
}>();

const chartRef = ref<EchartsUIType>();
const { renderEcharts } = useEcharts(chartRef);

type ChartOption = Parameters<typeof renderEcharts>[0];

function buildOption(): ChartOption {
  return {
    grid: {
      bottom: 0,
      containLabel: true,
      left: '1%',
      right: '2%',
      top: '14%',
    },
    legend: {
      top: 0,
    },
    series: [
      {
        data: props.trend.map((item) => item.total),
        itemStyle: { color: '#5ab1ef' },
        name: $t('page.dashboard.analyticsPage.trendTotal'),
        smooth: true,
        type: 'line',
      },
      {
        data: props.trend.map((item) => item.succeeded),
        itemStyle: { color: '#019680' },
        name: $t('page.aiCodeReviewPage.status.succeeded'),
        smooth: true,
        type: 'line',
      },
      {
        data: props.trend.map((item) => item.failed),
        itemStyle: { color: '#e4735a' },
        name: $t('page.aiCodeReviewPage.status.failed'),
        smooth: true,
        type: 'line',
      },
    ],
    tooltip: {
      trigger: 'axis',
    },
    xAxis: {
      axisTick: { show: false },
      boundaryGap: false,
      data: props.trend.map((item) => item.date),
      type: 'category',
    },
    yAxis: {
      axisTick: { show: false },
      minInterval: 1,
      type: 'value',
    },
  };
}

onMounted(() => {
  renderEcharts(buildOption());
});

watch(
  () => props.trend,
  () => {
    renderEcharts(buildOption());
  },
  { deep: true },
);
</script>
