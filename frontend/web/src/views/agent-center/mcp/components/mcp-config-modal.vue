<template>
  <NModal
    :show="show"
    preset="card"
    class="mcp-config-modal"
    style="width: 720px; max-width: 94vw"
    :title="$t('page.agentCenter.mcp.configTitle')"
    @update:show="emit('update:show', $event)"
  >
    <div class="flex flex-col gap-4">
      <div>
        <div class="mb-1 flex items-center justify-between">
          <label class="text-xs">{{ $t('page.agentCenter.mcp.apiKeySelectLabel') }}</label>
          <NButton text size="tiny" type="primary" class="go-profile-btn" @click="emit('goProfile')">
            {{ $t('page.agentCenter.mcp.manageKeys') }}
          </NButton>
        </div>
        <NSelect
          class="api-key-select"
          :value="selectedPrefix || null"
          :options="keyOptions"
          :loading="keysLoading"
          :placeholder="$t('page.agentCenter.mcp.apiKeySelectPlaceholder')"
          filterable
          @update:value="onSelectPrefix"
        />
        <NAlert v-if="!keysLoading && apiKeys.length === 0" type="warning" :bordered="false" class="mt-2">
          {{ $t('page.agentCenter.mcp.noApiKeyTip') }}
        </NAlert>
      </div>

      <pre class="config-preview m-0 overflow-auto rounded-md bg-black/5 p-3 text-xs dark:bg-white/5">{{ snippet }}</pre>
      <p class="text-muted-foreground m-0 text-xs">
        {{ $t('page.agentCenter.mcp.keySourceHint') }}
      </p>

      <div class="flex justify-end">
        <NButton
          type="primary"
          class="config-copy-btn"
          :disabled="selectedDomains.length === 0"
          :loading="keysLoading"
          @click="onCopy"
        >
          {{ $t('page.agentCenter.mcp.copyConfig') }}
        </NButton>
      </div>
    </div>
  </NModal>
</template>

<script setup lang="ts">
import type { UserApiKeyApi } from '#/api/core';
import type { MCPDomainInfo } from '#/api/agent-center/mcp';

import { computed } from 'vue';

import { NAlert, NButton, NModal, NSelect } from 'naive-ui';

import { message } from '#/adapter/naive';
import { $t } from '#/locales';

import { buildMcpConfig, copyTextToClipboard } from '../utils';

const props = withDefaults(
  defineProps<{
    apiKeys: UserApiKeyApi.UserApiKey[];
    keysLoading: boolean;
    plainKey: string;
    selectedDomains: MCPDomainInfo[];
    selectedPrefix: string;
    show: boolean;
  }>(),
  { apiKeys: () => [] },
);

const emit = defineEmits<{
  goProfile: [];
  selectPrefix: [prefix: string];
  'update:show': [value: boolean];
}>();

const keyOptions = computed(() =>
  props.apiKeys.map((item) => ({
    label: `${item.name} (${item.prefix})`,
    value: item.prefix,
  })),
);

const snippet = computed(() =>
  buildMcpConfig(props.selectedDomains, {
    apiKey: props.selectedPrefix ? props.plainKey : '',
  }),
);

function onSelectPrefix(value: null | string) {
  if (typeof value === 'string' && value && value !== props.selectedPrefix) {
    emit('selectPrefix', value);
  }
}

async function onCopy() {
  const ok = await copyTextToClipboard(snippet.value);
  if (ok) {
    message.success($t('page.agentCenter.mcp.copied'));
  } else {
    message.error($t('page.agentCenter.mcp.copyFailed'));
  }
}
</script>
