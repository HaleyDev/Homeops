<template>
  <div class="p-5">
    <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h2 class="text-lg font-semibold">
        {{ $t('page.dashboard.analytics') }}
      </h2>
      <NButton
        data-testid="refresh-all"
        :loading="isRefreshing"
        @click="refreshAll"
      >
        {{ $t('page.dashboard.analyticsPage.refresh') }}
      </NButton>
    </div>

    <!-- 平台核心指标卡 -->
    <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
      <MetricCard
        data-testid="metric-skill"
        :title="$t('page.dashboard.analyticsPage.skillTotal')"
        :value="skill.data.value?.total_count ?? null"
        :subtitle="
          skill.data.value
            ? $t('page.dashboard.analyticsPage.skillCustomBuiltin', {
                builtin: skill.data.value.builtin_count,
                custom: skill.data.value.custom_count,
              })
            : ''
        "
        :loading="skill.loading.value"
        :failed="skill.failed.value"
        @retry="skill.load"
      />
      <MetricCard
        data-testid="metric-mcp"
        :title="$t('page.dashboard.analyticsPage.mcpDomains')"
        :value="mcp.data.value?.domain_count ?? null"
        :subtitle="
          mcp.data.value
            ? $t('page.dashboard.analyticsPage.mcpToolsCount', {
                count: mcp.data.value.tool_count,
              })
            : ''
        "
        :loading="mcp.loading.value"
        :failed="mcp.failed.value"
        @retry="mcp.load"
      />
      <MetricCard
        data-testid="metric-knowledge"
        :title="$t('page.dashboard.analyticsPage.knowledgeTotal')"
        :value="knowledge.data.value?.knowledge_base_count ?? null"
        :subtitle="
          knowledge.data.value
            ? $t('page.dashboard.analyticsPage.knowledgeSummary', {
                chunks: knowledge.data.value.chunk_count,
                documents: knowledge.data.value.document_count,
              })
            : ''
        "
        :loading="knowledge.loading.value"
        :failed="knowledge.failed.value"
        @retry="knowledge.load"
      />
      <MetricCard
        data-testid="metric-memory"
        :title="$t('page.dashboard.analyticsPage.memoryTotal')"
        :value="memory.data.value?.document_count ?? null"
        :subtitle="
          memory.data.value
            ? $t('page.dashboard.analyticsPage.memorySummary', {
                chunks: memory.data.value.chunk_count,
                updated: memory.data.value.last_7d_updated_count,
              })
            : ''
        "
        :loading="memory.loading.value"
        :failed="memory.failed.value"
        @retry="memory.load"
      />
      <MetricCard
        data-testid="metric-review-total"
        :title="$t('page.dashboard.analyticsPage.reviewTotal')"
        :value="review.data.value?.total_count ?? null"
        :subtitle="
          review.data.value
            ? $t('page.dashboard.analyticsPage.reviewLast7d', {
                count: review.data.value.last_7d_count,
              })
            : ''
        "
        :loading="review.loading.value"
        :failed="review.failed.value"
        @retry="review.load"
      />
      <MetricCard
        data-testid="metric-review-rate"
        :title="$t('page.dashboard.analyticsPage.reviewSuccessRate')"
        :value="
          review.data.value ? `${review.data.value.success_rate}%` : null
        "
        :subtitle="
          review.data.value
            ? $t('page.dashboard.analyticsPage.reviewSucceededFailed', {
                failed: review.data.value.status_counts.FAILED,
                succeeded: review.data.value.status_counts.SUCCEEDED,
              })
            : ''
        "
        :loading="review.loading.value"
        :failed="review.failed.value"
        @retry="review.load"
      />
    </div>

    <!-- Code Review 趋势 -->
    <section class="card-box mt-5 p-5" data-testid="review-trend-card">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h3 class="text-base font-semibold">
          {{ $t('page.dashboard.analyticsPage.trendTitle') }}
        </h3>
        <NButtonGroup>
          <NButton
            v-for="item in trendDayOptions"
            :key="item"
            :data-testid="`range-${item}`"
            :type="days === item ? 'primary' : 'default'"
            @click="days = item"
          >
            {{ $t('page.dashboard.analyticsPage.lastDays', { days: item }) }}
          </NButton>
        </NButtonGroup>
      </div>
      <NSpin :show="review.loading.value && !!review.data.value">
        <div class="min-h-[320px]">
          <div
            v-if="review.failed.value && !review.data.value"
            class="flex h-[320px] flex-col items-center justify-center gap-2 text-sm"
          >
            <span class="text-muted-foreground">
              {{ $t('page.dashboard.analyticsPage.loadFailed') }}
            </span>
            <NButton size="small" @click="review.load">
              {{ $t('page.dashboard.analyticsPage.retry') }}
            </NButton>
          </div>
          <ReviewTrendChart
            v-else-if="review.data.value && review.data.value.trend.length > 0"
            :trend="review.data.value.trend"
          />
          <div
            v-else
            class="flex h-[320px] items-center justify-center"
          >
            <NSpin
              v-if="review.loading.value"
              size="large"
            />
            <NEmpty
              v-else
              :description="$t('page.dashboard.analyticsPage.empty')"
            />
          </div>
        </div>
      </NSpin>
    </section>

    <!-- 分布图 -->
    <div class="mt-5 grid grid-cols-1 gap-4 lg:grid-cols-3">
      <DistributionCard
        data-testid="review-status-card"
        :title="$t('page.dashboard.analyticsPage.statusDistributionTitle')"
        :loading="review.loading.value"
        :failed="review.failed.value"
        :has-data="hasReviewStatusData"
        @retry="review.load"
      >
        <ReviewStatusChart
          v-if="review.data.value"
          :status-counts="review.data.value.status_counts"
        />
      </DistributionCard>

      <DistributionCard
        data-testid="knowledge-status-card"
        :title="$t('page.dashboard.analyticsPage.knowledgeStatusTitle')"
        :loading="knowledge.loading.value"
        :failed="knowledge.failed.value"
        :has-data="hasKnowledgeDocData"
        @retry="knowledge.load"
      >
        <KnowledgeStatusChart
          v-if="knowledge.data.value"
          :status-counts="knowledge.data.value.status_counts"
        />
      </DistributionCard>

      <DistributionCard
        data-testid="memory-platform-card"
        :title="$t('page.dashboard.analyticsPage.memoryPlatformTitle')"
        :loading="memory.loading.value"
        :failed="memory.failed.value"
        :has-data="hasMemoryData"
        @retry="memory.load"
      >
        <MemoryPlatformChart
          v-if="memory.data.value"
          :platform-counts="memory.data.value.platform_counts"
        />
      </DistributionCard>

      <DistributionCard
        data-testid="skill-composition-card"
        :title="$t('page.dashboard.analyticsPage.skillCompositionTitle')"
        :loading="skill.loading.value"
        :failed="skill.failed.value"
        :has-data="hasSkillData"
        @retry="skill.load"
      >
        <SkillCompositionChart
          v-if="skill.data.value"
          :builtin-count="skill.data.value.builtin_count"
          :custom-count="skill.data.value.custom_count"
        />
      </DistributionCard>

      <DistributionCard
        data-testid="mcp-tools-card"
        :title="$t('page.dashboard.analyticsPage.mcpToolsDistributionTitle')"
        :loading="mcp.loading.value"
        :failed="mcp.failed.value"
        :has-data="!!mcp.data.value && mcp.data.value.domains.length > 0"
        @retry="mcp.load"
      >
        <MCPToolsChart
          v-if="mcp.data.value"
          :domains="mcp.data.value.domains"
        />
      </DistributionCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { ReviewTrendDays } from '#/api/system-setting';

import { computed, ref, watch } from 'vue';

import { NButton, NButtonGroup, NEmpty, NSpin } from 'naive-ui';

import {
  getCodeReviewOverviewApi,
  getKnowledgeOverviewApi,
  getMCPOverviewApi,
  getMemoryOverviewApi,
  getSkillOverviewApi,
} from '#/api/system-setting';
import { $t } from '#/locales';

import DistributionCard from './distribution-card.vue';
import KnowledgeStatusChart from './knowledge-status-chart.vue';
import MCPToolsChart from './mcp-tools-chart.vue';
import MemoryPlatformChart from './memory-platform-chart.vue';
import MetricCard from './metric-card.vue';
import ReviewStatusChart from './review-status-chart.vue';
import ReviewTrendChart from './review-trend-chart.vue';
import SkillCompositionChart from './skill-composition-chart.vue';
import { useOverviewResource } from './use-overview-resource';

const trendDayOptions: ReviewTrendDays[] = [7, 14, 30];

const days = ref<ReviewTrendDays>(14);
const skill = useOverviewResource(() => getSkillOverviewApi());
const mcp = useOverviewResource(() => getMCPOverviewApi());
const knowledge = useOverviewResource(() => getKnowledgeOverviewApi());
const memory = useOverviewResource(() => getMemoryOverviewApi());
const review = useOverviewResource(() =>
  getCodeReviewOverviewApi(days.value),
);

const isRefreshing = computed(
  () =>
    skill.loading.value ||
    mcp.loading.value ||
    knowledge.loading.value ||
    memory.loading.value ||
    review.loading.value,
);

const hasSkillData = computed(
  () =>
    !!skill.data.value &&
    skill.data.value.custom_count + skill.data.value.builtin_count > 0,
);

const hasReviewStatusData = computed(
  () =>
    !!review.data.value &&
    Object.values(review.data.value.status_counts).some((count) => count > 0),
);

const hasKnowledgeDocData = computed(
  () => !!knowledge.data.value && knowledge.data.value.document_count > 0,
);

const hasMemoryData = computed(
  () => !!memory.data.value && memory.data.value.document_count > 0,
);

function refreshAll() {
  skill.load();
  mcp.load();
  knowledge.load();
  memory.load();
  review.load();
}

watch(days, () => {
  void review.load();
});

refreshAll();
</script>
