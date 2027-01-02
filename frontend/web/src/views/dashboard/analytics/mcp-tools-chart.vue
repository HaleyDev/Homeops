<template>
  <EchartsUI ref="chartRef" height="300px" />
</template>

<script setup lang="ts">
import type { EchartsUIType } from '@vben/plugins/echarts';

import type { MCPOverviewDomain } from '#/api/system-setting';

import { onMounted, ref, watch } from 'vue';

import { EchartsUI, useEcharts } from '@vben/plugins/echarts';

const props = defineProps<{
  domains: MCPOverviewDomain[];
}>();

const chartRef = ref<EchartsUIType>();
const { renderEcharts } = useEcharts(chartRef);

type ChartOption = Parameters<typeof renderEcharts>[0];

function buildOption(): ChartOption {
  const sorted = [...props.domains]
    .sort((a, b) => b.tool_count - a.tool_count)
    .slice(0, 10)
    .reverse();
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
        data: sorted.map((item) => item.tool_count),
        itemStyle: {
          borderRadius: [0, 4, 4, 0],
          color: '#5ab1ef',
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
      data: sorted.map((item) => item.display_name || item.domain_key),
      type: 'category',
    },
  };
}

onMounted(() => {
  renderEcharts(buildOption());
});

watch(
  () => props.domains,
  () => {
    renderEcharts(buildOption());
  },
  { deep: true },
);
</script>
