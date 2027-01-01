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
          <h3 class="mb-2 text-sm font-semibold">
            {{ $t('page.aiCodeReviewPage.findings') }}
          </h3>
          <NEmpty
            v-if="result.findings.length === 0"
            size="small"
            class="py-5"
            :description="$t('page.aiCodeReviewPage.noFindings')"
          />
          <div v-else class="space-y-3">
            <article
              v-for="(finding, index) in result.findings"
              :key="index"
              class="border-border rounded-lg border p-4"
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
                <NTag v-if="finding.severity" size="small" :bordered="false">
                  {{ finding.severity }}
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
