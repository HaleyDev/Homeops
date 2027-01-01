<template>
  <NModal
    :show="show"
    preset="card"
    class="mcp-detail-modal"
    style="width: 680px; max-width: 94vw"
    :title="$t('page.agentCenter.mcp.detailTitle')"
    @update:show="emit('update:show', $event)"
  >
    <template v-if="domain">
      <div class="flex flex-col gap-6">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-lg font-semibold">{{ domain.display_name }}</span>
            <NTag size="small" type="info" :bordered="false">
              {{ domain.domain_key }}
            </NTag>
          </div>
          <p v-if="domain.description" class="text-muted-foreground mt-2 mb-0 text-sm">
            {{ domain.description }}
          </p>
        </div>

        <div>
          <div class="mb-2 font-medium">
            {{ $t('page.agentCenter.mcp.methodsTitle', { count: domain.tools.length }) }}
          </div>
          <NEmpty
            v-if="domain.tools.length === 0"
            :description="$t('page.agentCenter.mcp.noTools')"
            class="py-4"
          />
          <div v-else class="flex flex-col gap-2">
            <div
              v-for="tool in domain.tools"
              :key="tool.name"
              class="method-item rounded-md border p-3"
            >
              <code class="text-sm font-semibold">{{ tool.name }}</code>
              <p class="text-muted-foreground mt-1 mb-0 text-sm">
                {{ tool.description }}
              </p>
            </div>
          </div>
        </div>
      </div>
    </template>
  </NModal>
</template>

<script setup lang="ts">
import type { MCPDomainInfo } from '#/api/agent-center/mcp';

import { NEmpty, NModal, NTag } from 'naive-ui';

import { $t } from '#/locales';

defineProps<{
  domain: MCPDomainInfo | null;
  show: boolean;
}>();

const emit = defineEmits<{
  'update:show': [value: boolean];
}>();
</script>
