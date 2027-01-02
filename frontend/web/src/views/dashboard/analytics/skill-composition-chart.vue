<template>
  <EchartsUI ref="chartRef" height="300px" />
</template>

<script setup lang="ts">
import type { EchartsUIType } from '@vben/plugins/echarts';

import { onMounted, ref, watch } from 'vue';

import { EchartsUI, useEcharts } from '@vben/plugins/echarts';

import { $t } from '#/locales';

const props = defineProps<{
  builtinCount: number;
  customCount: number;
}>();

const chartRef = ref<EchartsUIType>();
const { renderEcharts } = useEcharts(chartRef);

type ChartOption = Parameters<typeof renderEcharts>[0];

function buildOption(): ChartOption {
  return {
    legend: {
      bottom: 0,
    },
    series: [
      {
        data: [
          {
            itemStyle: { color: '#5ab1ef' },
            name: $t('page.dashboard.analyticsPage.skillCustom'),
            value: props.customCount,
          },
          {
            itemStyle: { color: '#019680' },
            name: $t('page.dashboard.analyticsPage.skillBuiltin'),
            value: props.builtinCount,
          },
        ],
        label: { show: false },
        radius: ['0%', '70%'],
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
  () => [props.customCount, props.builtinCount],
  () => {
    renderEcharts(buildOption());
  },
);
</script>
