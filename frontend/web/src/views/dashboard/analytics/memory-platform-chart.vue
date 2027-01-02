<template>
  <EchartsUI ref="chartRef" height="300px" />
</template>

<script setup lang="ts">
import type { EchartsUIType } from '@vben/plugins/echarts';

import type { MemoryOverviewStats } from '#/api/system-setting';

import { onMounted, ref, watch } from 'vue';

import { EchartsUI, useEcharts } from '@vben/plugins/echarts';

import { $t } from '#/locales';

const props = defineProps<{
  platformCounts: MemoryOverviewStats['platform_counts'];
}>();

const chartRef = ref<EchartsUIType>();
const { renderEcharts } = useEcharts(chartRef);

type ChartOption = Parameters<typeof renderEcharts>[0];

function buildOption(): ChartOption {
  const sorted = [...props.platformCounts].slice(0, 10).reverse();
  return {
    grid: {
      bottom: 0,
      containLabel: true,
      left: '1%',
      right: '6%',
      top: '6%',
    },
    series: [
      {
        barMaxWidth: 18,
        data: sorted.map((item) => item.count),
        itemStyle: {
          borderRadius: [0, 4, 4, 0],
          color: '#019680',
        },
        type: 'bar',
      },
    ],
    tooltip: { trigger: 'axis' },
    xAxis: {
      minInterval: 1,
      type: 'value',
    },
    yAxis: {
      data: sorted.map(
        (item) =>
          item.platform ||
          $t('page.dashboard.analyticsPage.platformDefault'),
      ),
      type: 'category',
    },
  };
}

onMounted(() => {
  renderEcharts(buildOption());
});

watch(
  () => props.platformCounts,
  () => {
    renderEcharts(buildOption());
  },
  { deep: true },
);
</script>
