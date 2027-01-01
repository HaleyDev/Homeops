<template>
  <div class="p-5">
    <div class="mb-6">
      <h1 class="text-2xl font-semibold">{{ $t('page.aiCodeReview') }}</h1>
      <p class="text-muted-foreground mt-2 text-sm">
        {{ $t('page.aiCodeReviewPage.description') }}
      </p>
    </div>

    <NCard>
      <template #header>
        {{ $t('page.aiCodeReviewPage.listTitle') }}
      </template>
      <template #header-extra>
        <NButton
          v-if="isSuperuser"
          size="small"
          secondary
          @click="configVisible = true"
        >
          {{ $t('page.aiCodeReviewPage.reviewConfig.title') }}
        </NButton>
      </template>

      <NAlert v-if="loadFailed" type="error" class="mb-4">
        {{ $t('page.aiCodeReviewPage.loadFailed') }}
      </NAlert>

      <CodeReviewRunTable
        :loading="initialLoading"
        :runs="runs"
        @view-result="openResult"
      />
    </NCard>

    <ReviewConfigModal
      v-if="isSuperuser"
      :show="configVisible"
      @update:show="configVisible = $event"
    />

    <CodeReviewResultModal
      :show="resultVisible"
      :loading="resultLoading"
      :load-failed="resultLoadFailed"
      :result="activeResult"
      :run-id="activeRunId"
      @update:show="handleResultVisibility"
    />
  </div>
</template>

<script setup lang="ts">
import type { CodeReviewRun, CodeReviewRunResult } from '#/api/ai-review';

import {
  computed,
  onActivated,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  ref,
} from 'vue';

import { useUserStore } from '@vben/stores';

import { NAlert, NButton, NCard } from 'naive-ui';

import {
  getCodeReviewRunResultApi,
  getCodeReviewRunsApi,
} from '#/api/ai-review';
import { $t } from '#/locales';

import CodeReviewResultModal from './components/code-review-result-modal.vue';
import CodeReviewRunTable from './components/code-review-run-table.vue';
import ReviewConfigModal from './components/review-config-modal.vue';

const POLL_INTERVAL = 5000;

const userStore = useUserStore();
const isSuperuser = computed(() => {
  const roles = userStore.userInfo?.roles ?? userStore.userRoles ?? [];
  return roles.includes('super');
});

const configVisible = ref(false);
const runs = ref<CodeReviewRun[]>([]);
const initialLoading = ref(false);
const requestPending = ref(false);
const loadFailed = ref(false);
const hasLoaded = ref(false);
const pageActive = ref(true);
const pageVisible = ref(true);
const resultVisible = ref(false);
const resultLoading = ref(false);
const resultLoadFailed = ref(false);
const activeResult = ref<CodeReviewRunResult | null>(null);
const activeRunId = ref<null | number>(null);
let pollTimer: null | number = null;
let resultRequestSequence = 0;
let disposed = false;

onMounted(() => {
  pageVisible.value = document.visibilityState !== 'hidden';
  document.addEventListener('visibilitychange', handleVisibilityChange);
  void loadRuns();
  syncPolling();
});

onActivated(() => {
  pageActive.value = true;
  void loadRuns();
  syncPolling();
});

onDeactivated(() => {
  pageActive.value = false;
  stopPolling();
});

onBeforeUnmount(() => {
  disposed = true;
  resultRequestSequence += 1;
  stopPolling();
  document.removeEventListener('visibilitychange', handleVisibilityChange);
});

async function loadRuns() {
  if (disposed || requestPending.value) return;

  requestPending.value = true;
  if (!hasLoaded.value) initialLoading.value = true;

  try {
    const result = await getCodeReviewRunsApi();
    if (disposed) return;
    runs.value = result;
    loadFailed.value = false;
  } catch {
    if (!disposed) loadFailed.value = true;
  } finally {
    requestPending.value = false;
    if (!disposed) {
      hasLoaded.value = true;
      initialLoading.value = false;
    }
  }
}

async function openResult(run: CodeReviewRun) {
  const sequence = ++resultRequestSequence;
  activeRunId.value = run.id;
  activeResult.value = null;
  resultLoadFailed.value = false;
  resultLoading.value = true;
  resultVisible.value = true;

  try {
    const result = await getCodeReviewRunResultApi(run.id);
    if (sequence === resultRequestSequence && !disposed) {
      activeResult.value = result;
    }
  } catch {
    if (sequence === resultRequestSequence && !disposed) {
      resultLoadFailed.value = true;
    }
  } finally {
    if (sequence === resultRequestSequence && !disposed) {
      resultLoading.value = false;
    }
  }
}

function handleResultVisibility(visible: boolean) {
  resultVisible.value = visible;
  if (visible) return;

  resultRequestSequence += 1;
  activeResult.value = null;
  activeRunId.value = null;
  resultLoading.value = false;
  resultLoadFailed.value = false;
}

function handleVisibilityChange() {
  pageVisible.value = document.visibilityState !== 'hidden';
  if (pageVisible.value) void loadRuns();
  syncPolling();
}

function syncPolling() {
  if (!pageActive.value || !pageVisible.value || disposed) {
    stopPolling();
    return;
  }
  if (pollTimer !== null) return;
  pollTimer = window.setInterval(() => {
    void loadRuns();
  }, POLL_INTERVAL);
}

function stopPolling() {
  if (pollTimer !== null) window.clearInterval(pollTimer);
  pollTimer = null;
}
</script>
