<template>
  <div class="memory-page p-5">
    <div class="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold">{{ $t('page.memory.title') }}</h1>
        <p class="text-muted-foreground mt-2 mb-0 text-sm">
          {{ $t('page.memory.description') }}
        </p>
      </div>
      <NButton type="primary" @click="openCreate">
        <template #icon>
          <IconifyIcon icon="lucide:plus" />
        </template>
        {{ $t('page.memory.create') }}
      </NButton>
    </div>

    <NCard>
      <template #header>
        <div class="flex items-center gap-2">
          <span>{{ $t('page.memory.listTitle') }}</span>
          <NTag type="primary" size="small" round :bordered="false">
            {{ total }}
          </NTag>
        </div>
      </template>
      <template #header-extra>
        <div class="flex flex-wrap items-center gap-4">
          <NCheckbox
            :checked="mineOnly"
            @update:checked="onMineChange"
          >
            {{ $t('page.memory.mineOnly') }}
          </NCheckbox>
          <NButton text size="small" :loading="loading" @click="() => loadMemories()">
            <template #icon>
              <IconifyIcon icon="lucide:rotate-cw" />
            </template>
            {{ $t('page.memory.refresh') }}
          </NButton>
        </div>
      </template>

      <div
        class="mb-4 grid grid-cols-1 items-center gap-3 md:grid-cols-2 xl:grid-cols-[minmax(220px,1.6fr)_minmax(160px,1fr)_minmax(160px,1fr)_minmax(170px,1fr)_auto]"
      >
        <NInput
          v-model:value="keyword"
          clearable
          :placeholder="$t('page.memory.searchPlaceholder')"
          @keyup.enter="applyFilters"
          @clear="applyFilters"
        >
          <template #prefix>
            <IconifyIcon icon="lucide:search" class="text-muted-foreground" />
          </template>
        </NInput>
        <NInput
          v-model:value="tagFilter"
          clearable
          :placeholder="$t('page.memory.tagFilterPlaceholder')"
          @keyup.enter="applyFilters"
          @clear="applyFilters"
        >
          <template #prefix>
            <IconifyIcon icon="lucide:tag" class="text-muted-foreground" />
          </template>
        </NInput>
        <NInput
          v-model:value="platformFilter"
          clearable
          :placeholder="$t('page.memory.platformFilterPlaceholder')"
          @keyup.enter="applyFilters"
          @clear="applyFilters"
        >
          <template #prefix>
            <IconifyIcon icon="lucide:monitor" class="text-muted-foreground" />
          </template>
        </NInput>
        <NSelect
          v-model:value="statusFilter"
          clearable
          :placeholder="$t('page.memory.statusPlaceholder')"
          :options="statusOptions"
          @update:value="applyFilters"
        />
        <div class="flex items-center gap-2">
          <NButton :disabled="loading" @click="applyFilters">
            {{ $t('page.memory.search') }}
          </NButton>
          <NButton
            text
            :disabled="!hasActiveFilters || loading"
            @click="resetFilters"
          >
            {{ $t('page.memory.resetFilters') }}
          </NButton>
        </div>
      </div>

      <NDataTable
        remote
        :bordered="true"
        :single-line="true"
        :columns="columns"
        :data="items"
        :loading="loading"
        :pagination="tablePagination"
        :row-key="rowKey"
        :scroll-x="1050"
        class="memory-table"
        @update:page="onPageChange"
        @update:page-size="onPageSizeChange"
      >
        <template #empty>
          <NEmpty
            class="py-12"
            :description="
              hasActiveFilters
                ? $t('page.memory.table.noMatch')
                : $t('page.memory.table.empty')
            "
          >
            <template v-if="hasActiveFilters" #extra>
              <NButton size="small" @click="resetFilters">
                {{ $t('page.memory.resetFilters') }}
              </NButton>
            </template>
          </NEmpty>
        </template>
      </NDataTable>
    </NCard>

    <MemoryFormModal
      :show="formVisible"
      :lock-valid="!editingMemory || Boolean(editLockToken)"
      :memory="editingMemory"
      :saving="saving"
      @submit="saveMemory"
      @update:show="onFormVisibleChange"
    />

    <MemoryDetailDrawer
      v-model:show="detailVisible"
      :memory="detailMemory"
      :can-manage="detailMemory ? canManage(detailMemory) : false"
      :vectorizing="Boolean(
        detailMemory &&
          vectorizingIds.has(detailMemory.id),
      )"
      @edit="onDetailEdit"
      @vectorize="triggerVectorize"
    />
  </div>
</template>

<script setup lang="ts">
import type {
  DataTableColumns,
  PaginationProps,
  TagProps,
} from 'naive-ui';

import type {
  MemoryDocument,
  MemoryVectorizationStatus,
  SaveMemoryParams,
} from '#/api/memory';

import { computed, h, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue';

import { IconifyIcon } from '@vben/icons';
import { useUserStore } from '@vben/stores';
import {
  NButton,
  NCard,
  NCheckbox,
  NDataTable,
  NEmpty,
  NInput,
  NSelect,
  NTag,
} from 'naive-ui';

import { dialog, message } from '#/adapter/naive';
import {
  acquireMemoryEditLockApi,
  createMemoryApi,
  deleteMemoryApi,
  getMemoriesApi,
  getMemoryApi,
  releaseMemoryEditLockApi,
  renewMemoryEditLockApi,
  updateMemoryApi,
  vectorizeMemoryApi,
} from '#/api/memory';
import { $t } from '#/locales';

import MemoryDetailDrawer from './components/memory-detail-drawer.vue';
import MemoryFormModal from './components/memory-form-modal.vue';
import { getMemoryExcerpt, splitVisibleTags } from './memory-utils';

const POLL_INTERVAL = 3000;
const EDIT_LOCK_RENEW_INTERVAL = 20_000;

const userStore = useUserStore();

const items = ref<MemoryDocument[]>([]);
const loading = ref(false);
const saving = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);

const keyword = ref('');
const tagFilter = ref('');
const platformFilter = ref('');
const statusFilter = ref<MemoryVectorizationStatus | null>(null);
const mineOnly = ref(false);

const formVisible = ref(false);
const editingMemory = ref<MemoryDocument | null>(null);
const detailVisible = ref(false);
const detailMemory = ref<MemoryDocument | null>(null);
const vectorizingIds = ref<Set<number>>(new Set());
const openingEditIds = ref<Set<number>>(new Set());
const editLockToken = ref('');

const vectorizingIdsPending = new Set<number>();
const openingEditIdsPending = new Set<number>();
let loadSequence = 0;
let pollTimer: ReturnType<typeof setInterval> | null = null;
let editRenewTimer: ReturnType<typeof setInterval> | null = null;
let editRenewInFlight = false;
let pageActive = false;

const statusOptions = computed(() => [
  { label: $t('page.memory.status.pending'), value: 'pending' },
  { label: $t('page.memory.status.processing'), value: 'processing' },
  { label: $t('page.memory.status.ready'), value: 'ready' },
  { label: $t('page.memory.status.failed'), value: 'failed' },
]);

const tablePagination = computed<PaginationProps>(() => ({
  itemCount: total.value,
  page: page.value,
  pageSize: pageSize.value,
  pageSizes: [10, 20, 50, 100],
  showSizePicker: true,
}));

const hasActiveFilters = computed(() =>
  Boolean(
    keyword.value.trim() ||
      tagFilter.value.trim() ||
      platformFilter.value.trim() ||
      statusFilter.value ||
      mineOnly.value,
  ),
);

const isSuperuser = computed(() => {
  const roles = userStore.userInfo?.roles ?? userStore.userRoles ?? [];
  return roles.includes('super');
});

const currentUserId = computed(() => {
  const raw = userStore.userInfo?.userId;
  const id = Number(raw);
  return raw !== undefined && raw !== null && Number.isInteger(id) && id > 0
    ? id
    : undefined;
});

function canManage(row: MemoryDocument) {
  return isSuperuser.value || row.owner_user === currentUserId.value;
}

function rowKey(row: MemoryDocument) {
  return row.id;
}

function statusTagType(status: MemoryVectorizationStatus): TagProps['type'] {
  if (status === 'ready') return 'success';
  if (status === 'processing') return 'info';
  if (status === 'failed') return 'error';
  return 'default';
}

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

const columns = computed<DataTableColumns<MemoryDocument>>(() => [
  {
    key: 'title',
    title: $t('page.memory.columns.title'),
    minWidth: 205,
    render: (row) =>
      h('div', { class: 'py-0.5' }, [
        h('div', { class: 'flex flex-wrap items-center gap-2' }, [
          h(
            'button',
            {
              type: 'button',
              class:
                'text-primary cursor-pointer break-words text-left text-sm font-medium hover:underline',
              onClick: () => openDetail(row),
            },
            row.title,
          ),
          row.is_editing
            ? h(
                NTag,
                {
                  type: 'warning',
                  size: 'small',
                  round: true,
                  bordered: false,
                  title: $t('page.memory.editingByTip', {
                    user: row.editing_by || '',
                  }),
                },
                () => $t('page.memory.editingBadge'),
              )
            : null,
        ]),
        h(
          'p',
          {
            class:
              'text-muted-foreground mt-1 mb-0 line-clamp-2 text-xs leading-relaxed',
          },
          getMemoryExcerpt(row.content) || '—',
        ),
      ]),
  },
  {
    key: 'tags',
    title: $t('page.memory.columns.tags'),
    width: 155,
    render: (row) => {
      if (row.tags.length === 0) {
        return h('span', { class: 'text-muted-foreground' }, '—');
      }
      const { visible, hidden } = splitVisibleTags(row.tags);
      return h(
        'div',
        { class: 'flex flex-wrap items-center gap-1.5' },
        [
          ...visible.map((tag) =>
            h(
              NTag,
              { key: tag, size: 'small', round: true, bordered: false },
              () => tag,
            ),
          ),
          hidden.length > 0
            ? h(
                NTag,
                {
                  size: 'small',
                  round: true,
                  bordered: false,
                  type: 'info',
                  title: hidden.join(', '),
                },
                () => `+${hidden.length}`,
              )
            : null,
        ],
      );
    },
  },
  {
    key: 'platform',
    title: $t('page.memory.columns.platformOwner'),
    width: 145,
    render: (row) =>
      h('div', { class: 'flex flex-col gap-1 py-0.5' }, [
        h('div', { class: 'flex items-center gap-1.5' }, [
          h(IconifyIcon, {
            icon: 'lucide:monitor',
            class: 'text-muted-foreground shrink-0 text-xs',
          }),
          h(
            'span',
            {
              class: row.platform
                ? 'truncate font-mono text-xs'
                : 'text-muted-foreground text-xs',
              title: row.platform || undefined,
            },
            row.platform || $t('page.memory.generalPlatform'),
          ),
        ]),
        h('div', { class: 'text-muted-foreground flex items-center gap-1.5' }, [
          h(IconifyIcon, {
            icon: 'lucide:user',
            class: 'shrink-0 text-xs',
          }),
          h(
            'span',
            { class: 'truncate text-xs', title: row.owner_username },
            row.owner_username || '-',
          ),
        ]),
      ]),
  },
  {
    key: 'vectorization_status',
    title: $t('page.memory.columns.status'),
    width: 100,
    render: (row) =>
      h(
        NTag,
        {
          type: statusTagType(row.vectorization_status),
          size: 'small',
          round: true,
          bordered: false,
          title:
            row.vectorization_status === 'failed' ? row.error_message : undefined,
        },
        () => $t(`page.memory.status.${row.vectorization_status}`),
      ),
  },
  {
    key: 'version',
    title: $t('page.memory.columns.version'),
    width: 115,
    render: (row) =>
      h('div', { class: 'flex flex-col items-start gap-1' }, [
        h(
          'span',
          {
            class:
              'bg-muted/60 rounded-md px-1.5 py-0.5 font-mono text-xs font-medium',
          },
          `v${row.version}`,
        ),
        h(
          'span',
          { class: 'text-muted-foreground text-xs' },
          $t('page.memory.table.versionDetail', {
            active: row.active_version,
            chunks: row.chunk_count,
          }),
        ),
      ]),
  },
  {
    key: 'updated_at',
    title: $t('page.memory.columns.updatedAt'),
    width: 140,
    render: (row) =>
      h(
        'span',
        { class: 'text-muted-foreground whitespace-nowrap text-xs' },
        formatDate(row.updated_at),
      ),
  },
  {
    key: 'actions',
    title: $t('page.memory.columns.actions'),
    width: 190,
    fixed: 'right',
    render: (row) => {
      const manageable = canManage(row);
      const busy = row.vectorization_status === 'processing';
      const locked = row.is_editing;
      return h(
        'div',
        { class: 'flex flex-nowrap items-center gap-2 whitespace-nowrap' },
        [
          h(
            NButton,
            {
              text: true,
              type: 'primary',
              size: 'small',
              onClick: () => openDetail(row),
            },
            () => $t('page.memory.actions.view'),
          ),
          h(
            NButton,
            {
              text: true,
              type: 'primary',
              size: 'small',
              disabled: !manageable || busy || locked,
              loading: openingEditIds.value.has(row.id),
              onClick: () => void openEdit(row),
            },
            () => $t('page.memory.actions.edit'),
          ),
          h(
            NButton,
            {
              text: true,
              type: 'primary',
              size: 'small',
              disabled: !manageable || busy || locked,
              loading: vectorizingIds.value.has(row.id),
              onClick: () => triggerVectorize(row),
            },
            () =>
              row.chunk_count > 0
                ? $t('page.memory.actions.reVectorize')
                : $t('page.memory.actions.vectorize'),
          ),
          h(
            NButton,
            {
              text: true,
              type: 'error',
              size: 'small',
              disabled: !manageable || locked,
              onClick: () => confirmDelete(row),
            },
            () => $t('page.memory.actions.delete'),
          ),
        ],
      );
    },
  },
]);

async function loadMemories(options: { background?: boolean } = {}) {
  if (options.background && loading.value) return;
  const seq = ++loadSequence;
  if (!options.background) loading.value = true;
  try {
    const result = await getMemoriesApi({
      keyword: keyword.value.trim() || undefined,
      mine: mineOnly.value || undefined,
      page: page.value,
      page_size: pageSize.value,
      platform: platformFilter.value.trim() || undefined,
      tag: tagFilter.value.trim() || undefined,
      vectorization_status: statusFilter.value || undefined,
    });
    if (seq !== loadSequence) return;
    items.value = result.items;
    total.value = result.total;
    if (detailVisible.value && detailMemory.value) {
      const matched = result.items.find(
        (item) => item.id === detailMemory.value?.id,
      );
      if (matched) detailMemory.value = matched;
    }
  } catch {
    // Global request interceptor already surfaces the error message.
  } finally {
    if (seq === loadSequence) loading.value = false;
    syncPolling();
  }
}

function applyFilters() {
  page.value = 1;
  loadMemories();
}

function onMineChange(value: boolean) {
  mineOnly.value = value;
  applyFilters();
}

function resetFilters() {
  keyword.value = '';
  tagFilter.value = '';
  platformFilter.value = '';
  statusFilter.value = null;
  mineOnly.value = false;
  applyFilters();
}

function onPageChange(nextPage: number) {
  page.value = nextPage;
  loadMemories();
}

function onPageSizeChange(nextSize: number) {
  pageSize.value = nextSize;
  page.value = 1;
  loadMemories();
}

function openCreate() {
  editingMemory.value = null;
  formVisible.value = true;
}

async function openEdit(row: MemoryDocument) {
  if (
    !canManage(row) ||
    row.vectorization_status === 'processing' ||
    openingEditIdsPending.has(row.id)
  ) {
    return;
  }
  openingEditIdsPending.add(row.id);
  openingEditIds.value = new Set(openingEditIdsPending);
  try {
    const result = await acquireMemoryEditLockApi(row.id);
    editingMemory.value = row;
    editLockToken.value = result.lock_token;
    formVisible.value = true;
    startEditRenew(row.id, result.lock_token);
    await loadMemories({ background: true });
  } catch {
    await loadMemories({ background: true });
  } finally {
    openingEditIdsPending.delete(row.id);
    openingEditIds.value = new Set(openingEditIdsPending);
  }
}

function onDetailEdit(row: MemoryDocument) {
  detailVisible.value = false;
  void openEdit(row);
}

async function openDetail(row: MemoryDocument) {
  detailMemory.value = row;
  detailVisible.value = true;
  try {
    const fresh = await getMemoryApi(row.id);
    if (detailVisible.value && detailMemory.value?.id === fresh.id) {
      detailMemory.value = fresh;
    }
  } catch {
    // Keep already-loaded row data when refresh fails.
  }
}

async function saveMemory(value: SaveMemoryParams) {
  if (saving.value) return;
  const currentEditDoc = editingMemory.value;
  const token = editLockToken.value;
  if (currentEditDoc && !token) {
    message.warning($t('page.memory.messages.editLockLostTip'));
    return;
  }

  saving.value = true;
  try {
    if (currentEditDoc && token) {
      await updateMemoryApi(currentEditDoc.id, {
        ...value,
        lock_token: token,
      });
      clearEditSession({ release: false });
    } else {
      await createMemoryApi(value);
    }
    message.success($t('page.memory.messages.saveSuccess'));
    formVisible.value = false;
    await loadMemories();
  } catch (error) {
    if (
      currentEditDoc &&
      token &&
      editLockToken.value === token &&
      getHttpStatus(error) === 409
    ) {
      stopEditRenewTimer();
      editLockToken.value = '';
    }
    if (pageActive) await loadMemories({ background: true });
  } finally {
    saving.value = false;
  }
}

function getHttpStatus(error: unknown): number | undefined {
  if (typeof error !== 'object' || error === null) return undefined;
  const response = (error as { response?: { status?: unknown } }).response;
  return typeof response?.status === 'number' ? response.status : undefined;
}

function stopEditRenewTimer() {
  if (editRenewTimer) {
    clearInterval(editRenewTimer);
    editRenewTimer = null;
  }
}

function clearEditSession(options: { release: boolean }) {
  const token = editLockToken.value;
  const docId = editingMemory.value?.id;
  stopEditRenewTimer();
  editLockToken.value = '';
  if (options.release && token && docId) {
    releaseMemoryEditLockApi(docId, token).catch(() => {});
  }
}

function onFormVisibleChange(visible: boolean) {
  if (visible) {
    formVisible.value = true;
    return;
  }
  clearEditSession({ release: true });
  formVisible.value = false;
  if (pageActive) void loadMemories({ background: true });
}

function startEditRenew(docId: number, token: string) {
  stopEditRenewTimer();
  editRenewTimer = setInterval(() => {
    void renewActiveEditLock(docId, token);
  }, EDIT_LOCK_RENEW_INTERVAL);
}

async function renewActiveEditLock(docId: number, token: string) {
  if (editRenewInFlight || editLockToken.value !== token) return;
  editRenewInFlight = true;
  try {
    await renewMemoryEditLockApi(docId, token);
  } catch {
    if (editLockToken.value === token) {
      stopEditRenewTimer();
      editLockToken.value = '';
    }
  } finally {
    editRenewInFlight = false;
  }
}

async function triggerVectorize(row: MemoryDocument) {
  if (vectorizingIdsPending.has(row.id)) return;
  vectorizingIdsPending.add(row.id);
  vectorizingIds.value = new Set(vectorizingIdsPending);
  try {
    const updated = await vectorizeMemoryApi(row.id);
    message.success($t('page.memory.messages.vectorizeDispatched'));
    if (detailMemory.value?.id === updated.id) {
      detailMemory.value = updated;
    }
    await loadMemories({ background: true });
  } catch {
    // Global interceptor shows 409/503 or permission errors.
  } finally {
    vectorizingIdsPending.delete(row.id);
    vectorizingIds.value = new Set(vectorizingIdsPending);
  }
}

function confirmDelete(row: MemoryDocument) {
  dialog.warning({
    title: $t('page.memory.messages.deleteTitle'),
    content: $t('page.memory.messages.deleteContent', { title: row.title }),
    positiveText: $t('page.memory.actions.delete'),
    negativeText: $t('page.memory.actions.cancel'),
    onPositiveClick: async () => {
      try {
        await deleteMemoryApi(row.id);
        message.success($t('page.memory.messages.deleteSuccess'));
        if (detailMemory.value?.id === row.id) detailVisible.value = false;
        if (items.value.length === 1 && page.value > 1) page.value -= 1;
        await loadMemories();
      } catch {
        // Global interceptor shows the error message.
      }
    },
  });
}

function syncPolling() {
  const shouldPoll =
    pageActive && items.value.some((row) => row.vectorization_status === 'processing');
  if (shouldPoll && !pollTimer) {
    pollTimer = setInterval(() => loadMemories({ background: true }), POLL_INTERVAL);
  } else if (!shouldPoll && pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function startLifecycle() {
  pageActive = true;
  syncPolling();
}

function stopLifecycle() {
  pageActive = false;
  loadSequence += 1;
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  clearEditSession({ release: true });
  if (formVisible.value) formVisible.value = false;
}

onMounted(() => {
  startLifecycle();
  loadMemories();
});
onActivated(() => {
  if (!pageActive) {
    startLifecycle();
    loadMemories({ background: true });
  }
});
onDeactivated(stopLifecycle);
onBeforeUnmount(stopLifecycle);
</script>
