<template>
  <NDrawer
    :show="show"
    :width="drawerWidth"
    placement="right"
    @update:show="emit('update:show', $event)"
  >
    <NDrawerContent :title="memory?.title || ''" closable>
      <template v-if="memory">
        <div class="mb-4 flex flex-wrap items-center gap-3 text-sm">
          <NTag
            :type="statusTagType(memory.vectorization_status)"
            round
            :bordered="false"
          >
            {{ $t(`page.memory.status.${memory.vectorization_status}`) }}
          </NTag>
          <NTag
            v-if="memory.is_editing"
            type="warning"
            round
            :bordered="false"
            :title="$t('page.memory.editingByTip', { user: memory.editing_by || '' })"
          >
            {{ $t('page.memory.editingBadge') }}
          </NTag>
          <span class="text-muted-foreground">
            {{ $t('page.memory.detail.versionInfo') }}: v{{ memory.version }} /
            {{ $t('page.memory.detail.activeVersion') }}: v{{
              memory.active_version
            }}
          </span>
          <span class="text-muted-foreground">
            {{ $t('page.memory.detail.chunkCount') }}: {{ memory.chunk_count }}
          </span>
        </div>

        <NAlert
          v-if="memory.vectorization_status === 'failed' && memory.error_message"
          type="error"
          :bordered="false"
          class="mb-4"
        >
          <div class="font-medium">
            {{ $t('page.memory.detail.failedTip') }}
          </div>
          <div class="mt-1 break-words text-xs">{{ memory.error_message }}</div>
        </NAlert>

        <div class="mb-4 flex flex-col gap-2 text-sm">
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-muted-foreground font-medium">
              {{ $t('page.memory.columns.tags') }}:
            </span>
            <NTag
              v-for="tag in memory.tags"
              :key="tag"
              size="small"
              round
              :bordered="false"
            >
              {{ tag }}
            </NTag>
            <span v-if="memory.tags.length === 0" class="text-muted-foreground">
              -
            </span>
          </div>
          <div>
            <span class="text-muted-foreground font-medium">
              {{ $t('page.memory.columns.platform') }}:
            </span>
            {{ memory.platform || $t('page.memory.generalPlatform') }}
          </div>
          <div>
            <span class="text-muted-foreground font-medium">
              {{ $t('page.memory.detail.owner') }}:
            </span>
            {{ memory.owner_username }}
          </div>
          <div>
            <span class="text-muted-foreground font-medium">
              {{ $t('page.memory.detail.updatedAt') }}:
            </span>
            {{ formatDate(memory.updated_at) }}
          </div>
        </div>

        <NDivider />

        <pre
          class="border-border bg-muted/30 m-0 max-h-[60vh] overflow-auto whitespace-pre-wrap break-words rounded-lg border p-4 font-mono text-xs leading-relaxed"
          >{{ memory.content }}</pre>
      </template>

      <template #footer>
        <div v-if="memory" class="flex justify-end gap-2">
          <NButton @click="emit('update:show', false)">
            {{ $t('page.memory.actions.close') }}
          </NButton>
          <template v-if="canManage">
            <NButton
              :loading="vectorizing"
              :disabled="
                memory.vectorization_status === 'processing' || memory.is_editing
              "
              @click="emit('vectorize', memory)"
            >
              {{
                memory.chunk_count > 0
                  ? $t('page.memory.actions.reVectorize')
                  : $t('page.memory.actions.vectorize')
              }}
            </NButton>
            <NButton
              type="primary"
              :disabled="
                memory.vectorization_status === 'processing' || memory.is_editing
              "
              @click="emit('edit', memory)"
            >
              {{ $t('page.memory.actions.edit') }}
            </NButton>
          </template>
        </div>
      </template>
    </NDrawerContent>
  </NDrawer>
</template>

<script setup lang="ts">
import type { TagProps } from 'naive-ui';

import type { MemoryDocument, MemoryVectorizationStatus } from '#/api/memory';

import { computed } from 'vue';

import {
  NAlert,
  NButton,
  NDivider,
  NDrawer,
  NDrawerContent,
  NTag,
} from 'naive-ui';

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

withDefaults(
  defineProps<{
    canManage?: boolean;
    memory?: MemoryDocument | null;
    show: boolean;
    vectorizing?: boolean;
  }>(),
  {
    canManage: false,
    memory: null,
    vectorizing: false,
  },
);

const emit = defineEmits<{
  edit: [value: MemoryDocument];
  vectorize: [value: MemoryDocument];
  'update:show': [value: boolean];
}>();

const drawerWidth = computed(() => Math.min(820, window.innerWidth - 24));
</script>
