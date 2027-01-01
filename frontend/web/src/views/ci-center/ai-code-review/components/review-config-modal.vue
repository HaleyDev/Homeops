<template>
  <NModal
    v-model:show="visible"
    preset="card"
    :bordered="false"
    :title="$t('page.aiCodeReviewPage.reviewConfig.title')"
    style="width: min(780px, 92vw)"
  >
    <p class="text-muted-foreground mb-4 text-xs leading-5">
      {{ $t('page.aiCodeReviewPage.reviewConfig.description') }}
    </p>

    <div class="mb-3 flex items-center gap-2 text-sm font-medium">
      <span>{{ $t('page.aiCodeReviewPage.reviewConfig.skillSectionTitle') }}</span>
      <span class="text-muted-foreground text-xs font-normal">
        {{ configs.length }}/{{ MAX_SKILLS }}
      </span>
    </div>

    <NAlert v-if="loadFailed" type="error" class="mb-4" :bordered="false">
      {{ $t('page.aiCodeReviewPage.reviewConfig.loadFailed') }}
    </NAlert>

    <div class="mb-4 flex flex-wrap items-center gap-3">
      <NSelect
        v-model:value="selectedSkill"
        class="min-w-60 flex-1"
        filterable
        :disabled="reachedLimit"
        :loading="candidatesLoading"
        :options="skillOptions"
        :placeholder="$t('page.aiCodeReviewPage.reviewConfig.placeholder')"
      />
      <NButton
        type="primary"
        :disabled="!selectedSkill || reachedLimit"
        :loading="adding"
        @click="handleAdd"
      >
        {{ $t('page.aiCodeReviewPage.reviewConfig.add') }}
      </NButton>
    </div>
    <p v-if="reachedLimit" class="text-muted-foreground mb-3 text-xs">
      {{ $t('page.aiCodeReviewPage.reviewConfig.maxHint') }}
    </p>

    <NDataTable
      size="small"
      :columns="columns"
      :data="configs"
      :loading="initialLoading"
      :max-height="360"
      :row-key="(row: CodeReviewConfigEntry) => row.id"
    >
      <template #empty>
        <NEmpty :description="$t('page.aiCodeReviewPage.reviewConfig.empty')" />
      </template>
    </NDataTable>
  </NModal>
</template>

<script setup lang="ts">
import type { DataTableColumns } from 'naive-ui';

import type { CodeReviewConfigEntry } from '#/api/ai-review';

import { computed, h, ref, watch } from 'vue';

import {
  NAlert,
  NButton,
  NDataTable,
  NEmpty,
  NModal,
  NPopconfirm,
  NSelect,
} from 'naive-ui';

import { message } from '#/adapter/naive';
import {
  createConfigEntryApi,
  deleteConfigEntryApi,
  getConfigEntriesApi,
} from '#/api/ai-review';
import { getSkillsApi } from '#/api/skill-hub';
import { $t } from '#/locales';

const props = defineProps<{
  show: boolean;
}>();

const emit = defineEmits<{
  'update:show': [value: boolean];
}>();

const MAX_SKILLS = 10;

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
});

const configs = ref<CodeReviewConfigEntry[]>([]);
const candidates = ref<string[]>([]);
const selectedSkill = ref<null | string>(null);
const initialLoading = ref(false);
const candidatesLoading = ref(false);
const loadFailed = ref(false);
const adding = ref(false);

const reachedLimit = computed(() => configs.value.length >= MAX_SKILLS);
const skillOptions = computed(() => {
  const configured = new Set(configs.value.map((item) => item.skill_name));
  return candidates.value
    .filter((name) => !configured.has(name))
    .map((name) => ({ label: name, value: name }));
});

const columns = computed<DataTableColumns<CodeReviewConfigEntry>>(() => [
  {
    key: 'skill_name',
    title: 'Skill',
    width: 180,
  },
  {
    key: 'current_version',
    title: $t('page.aiCodeReviewPage.reviewConfig.currentVersion'),
    width: 120,
    render: (row) => row.current_version || '—',
  },
  {
    key: 'description',
    title: $t('page.aiCodeReviewPage.reviewConfig.descriptionColumn'),
    ellipsis: { tooltip: true },
    render: (row) => row.description || '—',
  },
  {
    key: 'actions',
    title: $t('page.aiCodeReviewPage.reviewConfig.actions'),
    align: 'right',
    width: 100,
    render: (row) =>
      h(
        NPopconfirm,
        {
          onPositiveClick: () => handleRemove(row),
        },
        {
          trigger: () =>
            h(
              NButton,
              { size: 'small', text: true, type: 'error' },
              {
                default: () =>
                  $t('page.aiCodeReviewPage.reviewConfig.remove'),
              },
            ),
          default: () =>
            $t('page.aiCodeReviewPage.reviewConfig.removeConfirm'),
        },
      ),
  },
]);

watch(
  () => props.show,
  (isOpen) => {
    if (!isOpen) return;
    selectedSkill.value = null;
    void loadConfigs();
    void loadCandidates();
  },
  { immediate: true },
);

async function loadConfigs() {
  initialLoading.value = true;
  try {
    configs.value = await getConfigEntriesApi();
    loadFailed.value = false;
  } catch {
    loadFailed.value = true;
  } finally {
    initialLoading.value = false;
  }
}

async function loadCandidates() {
  candidatesLoading.value = true;
  try {
    const result = await getSkillsApi({ kind: 'custom', page_size: 100 });
    candidates.value = result.items
      .filter((item) => Boolean(item.current_version))
      .map((item) => item.name)
      .sort();
  } catch {
    candidates.value = [];
  } finally {
    candidatesLoading.value = false;
  }
}

async function handleAdd() {
  const name = selectedSkill.value;
  if (!name || reachedLimit.value || adding.value) return;

  adding.value = true;
  try {
    await createConfigEntryApi(name);
    selectedSkill.value = null;
    await loadConfigs();
    message.success($t('page.aiCodeReviewPage.reviewConfig.added'));
  } catch {
    message.error($t('page.aiCodeReviewPage.reviewConfig.addFailed'));
  } finally {
    adding.value = false;
  }
}

async function handleRemove(row: CodeReviewConfigEntry) {
  try {
    await deleteConfigEntryApi(row.id);
    await loadConfigs();
    message.success($t('page.aiCodeReviewPage.reviewConfig.removed'));
  } catch {
    message.error($t('page.aiCodeReviewPage.reviewConfig.removeFailed'));
  }
}
</script>
