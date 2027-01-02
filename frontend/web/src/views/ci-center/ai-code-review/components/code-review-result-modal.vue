<template>
  <NModal
    v-model:show="visible"
    preset="card"
    :title="title"
    style="width: min(860px, 92vw); max-height: 85vh; overflow-y: auto"
  >
    <NSpin :show="loading" class="min-h-40">
      <NAlert v-if="loadFailed" type="error" :bordered="false">
        {{ $t('page.aiCodeReviewPage.resultLoadFailed') }}
      </NAlert>
      <NEmpty
        v-else-if="!result && !loading"
        class="py-10"
        :description="$t('page.aiCodeReviewPage.noResult')"
      />
      <div v-else-if="result" class="space-y-5">
        <section v-if="result.skills && result.skills.length > 0">
          <h3 class="mb-2 text-sm font-semibold">
            {{ $t('page.aiCodeReviewPage.skillsColumn') }}
          </h3>
          <div class="flex flex-wrap gap-2">
            <NTag
              v-for="skill in result.skills"
              :key="`${skill.name}@${skill.version}`"
              size="small"
              :bordered="false"
            >
              {{ skill.name }}@{{ skill.version }}
            </NTag>
          </div>
        </section>

        <section>
          <h3 class="mb-2 text-sm font-semibold">
            {{ $t('page.aiCodeReviewPage.summary') }}
          </h3>
          <p class="whitespace-pre-wrap break-words text-sm leading-6">
            {{ result.summary || '—' }}
          </p>
        </section>

        <section>
          <h3 class="mb-2 text-sm font-semibold">
            {{ $t('page.aiCodeReviewPage.suggestions') }}
          </h3>
          <p class="whitespace-pre-wrap break-words text-sm leading-6">
            {{ result.suggestions || '—' }}
          </p>
        </section>

        <section>
          <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h3 class="text-sm font-semibold">
              {{ $t('page.aiCodeReviewPage.findings') }}
            </h3>
            <div
              v-if="severitySummary.length > 0"
              class="flex flex-wrap gap-1.5"
              data-testid="finding-severity-summary"
            >
              <NTag
                v-for="item in severitySummary"
                :key="item.key"
                size="small"
                :type="item.type"
                :bordered="false"
                :data-severity="item.key"
              >
                {{ item.label }} {{ item.count }}
              </NTag>
            </div>
          </div>
          <NEmpty
            v-if="result.findings.length === 0"
            size="small"
            class="py-5"
            :description="$t('page.aiCodeReviewPage.noFindings')"
          />
          <div v-else class="space-y-3">
            <article
              v-for="(finding, index) in sortedFindings"
              :key="index"
              class="rounded-lg border p-4"
              :class="
                isHighSeverity(finding.severity)
                  ? 'border-l-4 border-red-500/60 border-l-red-500 bg-red-500/5'
                  : 'border-border'
              "
              :data-severity="normalizeSeverity(finding.severity) || 'unknown'"
            >
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div class="min-w-0">
                  <div class="break-all text-sm font-medium">
                    {{ finding.file_path || '—' }}
                  </div>
                  <div
                    v-if="formatLineRange(finding)"
                    class="text-muted-foreground mt-1 font-mono text-xs"
                  >
                    {{ formatLineRange(finding) }}
                  </div>
                </div>
                <NTag
                  v-if="finding.severity"
                  size="small"
                  :type="severityTagType(finding.severity)"
                  :bordered="false"
                >
                  {{ severityLabel(finding) }}
                </NTag>
              </div>
              <p class="mt-3 whitespace-pre-wrap break-words text-sm leading-6">
                {{ finding.message || '—' }}
              </p>
              <div v-if="finding.suggestion" class="mt-3 text-sm leading-6">
                <div class="text-muted-foreground mb-1">
                  {{ $t('page.aiCodeReviewPage.findingSuggestion') }}
                </div>
                <div class="whitespace-pre-wrap break-words">
                  {{ finding.suggestion }}
                </div>
              </div>
            </article>
          </div>
        </section>
      </div>
    </NSpin>
  </NModal>
</template>

<script setup lang="ts">
import type { TagProps } from 'naive-ui';

import type { CodeReviewFinding, CodeReviewRunResult } from '#/api/ai-review';

import { computed } from 'vue';

import { NAlert, NEmpty, NModal, NSpin, NTag } from 'naive-ui';

import { $t } from '#/locales';

const props = defineProps<{
  loadFailed: boolean;
  loading: boolean;
  result: CodeReviewRunResult | null;
  runId: null | number;
  show: boolean;
}>();

const emit = defineEmits<{
  'update:show': [value: boolean];
}>();

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
});
const title = computed(() =>
  $t('page.aiCodeReviewPage.resultTitle', { id: props.runId ?? '—' }),
);

const SEVERITY_KEYS = ['critical', 'high', 'medium', 'low', 'info'] as const;
const SEVERITY_RANK: Record<string, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
  info: 4,
};

function normalizeSeverity(severity?: null | string): string {
  return (severity ?? '').trim().toLowerCase();
}

function isHighSeverity(severity?: null | string): boolean {
  const normalized = normalizeSeverity(severity);
  return normalized === 'critical' || normalized === 'high';
}

function severityRank(severity?: null | string): number {
  return SEVERITY_RANK[normalizeSeverity(severity)] ?? 5;
}

function severityTagType(severity?: null | string): TagProps['type'] {
  switch (normalizeSeverity(severity)) {
    case 'critical':
    case 'high': {
      return 'error';
    }
    case 'info':
    case 'low': {
      return 'info';
    }
    case 'medium': {
      return 'warning';
    }
    default: {
      return 'default';
    }
  }
}

function severityLabel(finding: CodeReviewFinding): string {
  const key = normalizeSeverity(finding.severity);
  if (Object.hasOwn(SEVERITY_RANK, key)) {
    return $t(`page.aiCodeReviewPage.severity.${key}`);
  }
  return finding.severity ?? '';
}

const sortedFindings = computed<CodeReviewFinding[]>(() => {
  const findings = props.result?.findings ?? [];
  return findings
    .map((finding, index) => ({ finding, index }))
    .sort(
      (a, b) =>
        severityRank(a.finding.severity) - severityRank(b.finding.severity) ||
        a.index - b.index,
    )
    .map((entry) => entry.finding);
});

const severitySummary = computed(() => {
  const findings = props.result?.findings ?? [];
  return SEVERITY_KEYS.map((key) => ({
    key,
    label: $t(`page.aiCodeReviewPage.severity.${key}`),
    type: severityTagType(key),
    count: findings.filter(
      (item) => normalizeSeverity(item.severity) === key,
    ).length,
  })).filter((item) => item.count > 0);
});

function formatLineRange(finding: CodeReviewFinding) {
  if (finding.line_start === null || finding.line_start === undefined)
    return '';
  if (
    finding.line_end === null ||
    finding.line_end === undefined ||
    finding.line_end === finding.line_start
  ) {
    return String(finding.line_start);
  }
  return `${finding.line_start}-${finding.line_end}`;
}
</script>
