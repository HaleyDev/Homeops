<template>
  <div class="p-5">
    <div class="mb-5 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="m-0 text-2xl font-semibold">
          {{ $t('page.agentCenter.mcp.title') }}
        </h1>
        <p class="text-muted-foreground mt-1 mb-0 text-sm">
          {{ $t('page.agentCenter.mcp.description') }}
        </p>
      </div>
      <div class="flex gap-2">
        <NButton :loading="loading" @click="onRefresh">
          {{ $t('page.agentCenter.mcp.refresh') }}
        </NButton>
        <NButton
          type="primary"
          class="generate-config-btn"
          :disabled="selectedDomains.length === 0"
          @click="configVisible = true"
        >
          {{ $t('page.agentCenter.mcp.generateConfig') }}
        </NButton>
      </div>
    </div>

    <NAlert v-if="loadFailed" type="error" :bordered="false" class="mb-4">
      <div class="flex items-center justify-between">
        <span>{{ $t('page.agentCenter.mcp.loadFailed') }}</span>
        <NButton size="small" :loading="loading" @click="onRefresh">
          {{ $t('page.agentCenter.mcp.retry') }}
        </NButton>
      </div>
    </NAlert>

    <NSpin :show="loading && domains.length === 0">
      <NEmpty
        v-if="domains.length === 0 && !loading"
        :description="$t('page.agentCenter.mcp.empty')"
        class="py-16"
      />
      <NTable v-else :bordered="true" :single-line="false" size="small">
        <thead>
          <tr>
            <th class="w-10">
              <NCheckbox
                :checked="allSelected"
                :indeterminate="someSelected"
                @update:checked="onToggleAll"
              />
            </th>
            <th>{{ $t('page.agentCenter.mcp.colName') }}</th>
            <th>{{ $t('page.agentCenter.mcp.colDescription') }}</th>
            <th class="w-24">{{ $t('page.agentCenter.mcp.colTools') }}</th>
            <th class="w-28">{{ $t('page.agentCenter.mcp.colActions') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="domain in domains" :key="domain.domain_key" class="mcp-row">
            <td>
              <NCheckbox
                class="row-select-checkbox"
                :checked="selectedKeys.includes(domain.domain_key)"
                @update:checked="onToggleRow(domain.domain_key, $event)"
              />
            </td>
            <td>
              <div class="font-medium">{{ domain.display_name }}</div>
              <NTag size="small" type="info" :bordered="false" class="mt-1">
                {{ domain.domain_key }}
              </NTag>
            </td>
            <td class="text-muted-foreground text-sm">{{ domain.description }}</td>
            <td>{{ domain.tools.length }}</td>
            <td>
              <NButton size="small" class="detail-btn" @click="openDetail(domain)">
                {{ $t('page.agentCenter.mcp.detail') }}
              </NButton>
            </td>
          </tr>
        </tbody>
      </NTable>
    </NSpin>

    <MCPDetailModal
      :show="detailVisible"
      :domain="detailDomain"
      @update:show="detailVisible = $event"
    />

    <MCPConfigModal
      :show="configVisible"
      :selected-domains="selectedDomains"
      :api-keys="usableApiKeys"
      :selected-prefix="selectedPrefix"
      :plain-key="plainKey"
      :keys-loading="keysLoading || revealing"
      @update:show="configVisible = $event"
      @select-prefix="selectApiKey"
      @go-profile="goProfile"
    />
  </div>
</template>

<script setup lang="ts">
import type { UserApiKeyApi } from '#/api/core';
import type { MCPDomainInfo } from '#/api/agent-center/mcp';

import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';

import { useUserStore } from '@vben/stores';

import {
  NAlert,
  NButton,
  NCheckbox,
  NEmpty,
  NSpin,
  NTable,
  NTag,
} from 'naive-ui';

import { getMCPDomainsApi } from '#/api/agent-center';
import { getUserApiKeyListApi, revealUserApiKeyApi } from '#/api/core';
import { $t } from '#/locales';

import MCPConfigModal from './components/mcp-config-modal.vue';
import MCPDetailModal from './components/mcp-detail-modal.vue';

const router = useRouter();
const userStore = useUserStore();

const currentUserId = computed(() => {
  const raw = userStore.userInfo?.userId;
  const id = Number(raw);
  return raw !== undefined && raw !== null && Number.isInteger(id) && id > 0
    ? id
    : undefined;
});

const domains = ref<MCPDomainInfo[]>([]);
const loading = ref(false);
const loadFailed = ref(false);
const detailVisible = ref(false);
const detailDomain = ref<MCPDomainInfo | null>(null);
const configVisible = ref(false);
const selectedKeys = ref<string[]>([]);

const selectedDomains = computed(() =>
  domains.value.filter((item) => selectedKeys.value.includes(item.domain_key)),
);
const allSelected = computed(
  () =>
    domains.value.length > 0 &&
    selectedDomains.value.length === domains.value.length,
);
const someSelected = computed(
  () => selectedDomains.value.length > 0 && !allSelected.value,
);

const apiKeys = ref<UserApiKeyApi.UserApiKey[]>([]);
const keysLoading = ref(false);
const selectedPrefix = ref('');
const plainKey = ref('');
const revealing = ref(false);

const usableApiKeys = computed(() => apiKeys.value.filter((item) => item.is_usable));
const plainKeyCache = new Map<string, string>();
let revealSequence = 0;
let disposed = false;

async function fetchDomains() {
  if (loading.value) {
    return;
  }
  loading.value = true;
  loadFailed.value = false;
  try {
    domains.value = await getMCPDomainsApi();
    selectedKeys.value = [];
    configVisible.value = false;
  } catch {
    loadFailed.value = true;
  } finally {
    loading.value = false;
  }
}

async function loadKeys() {
  if (keysLoading.value) {
    return;
  }
  keysLoading.value = true;
  try {
    const list = await getUserApiKeyListApi(
      currentUserId.value !== undefined
        ? { user_id: currentUserId.value }
        : undefined,
    );
    if (disposed) {
      return;
    }
    apiKeys.value = list;
    const usable = usableApiKeys.value;
    if (usable.length === 0) {
      selectedPrefix.value = '';
      plainKey.value = '';
    } else if (!usable.some((item) => item.prefix === selectedPrefix.value)) {
      const first = usable[0];
      if (first) {
        await selectApiKey(first.prefix);
      }
    }
  } catch {
    // 列表拉取失败由全局响应拦截器提示；页面主体仍展示 MCP 列表。
  } finally {
    if (!disposed) {
      keysLoading.value = false;
    }
  }
}

async function selectApiKey(prefix: string) {
  selectedPrefix.value = prefix;
  const cached = plainKeyCache.get(prefix);
  if (cached) {
    plainKey.value = cached;
    return;
  }

  const sequence = ++revealSequence;
  revealing.value = true;
  plainKey.value = '';
  try {
    const result = await revealUserApiKeyApi(prefix);
    if (disposed || sequence !== revealSequence || selectedPrefix.value !== prefix) {
      return;
    }
    plainKeyCache.set(prefix, result.api_key);
    plainKey.value = result.api_key;
  } catch {
    // 解密失败由全局响应拦截器提示，配置里保留占位符不伪造 Key。
  } finally {
    if (!disposed && sequence === revealSequence) {
      revealing.value = false;
    }
  }
}

function openDetail(domain: MCPDomainInfo) {
  detailDomain.value = domain;
  detailVisible.value = true;
}

function goProfile() {
  configVisible.value = false;
  detailVisible.value = false;
  void router.push('/profile');
}

function onToggleRow(domainKey: string, checked: boolean) {
  const next = new Set(selectedKeys.value);
  if (checked) {
    next.add(domainKey);
  } else {
    next.delete(domainKey);
  }
  selectedKeys.value = domains.value
    .map((item) => item.domain_key)
    .filter((key) => next.has(key));
}

function onToggleAll(checked: boolean) {
  selectedKeys.value = checked ? domains.value.map((item) => item.domain_key) : [];
}

function onRefresh() {
  void fetchDomains();
  void loadKeys();
}

onMounted(() => {
  void fetchDomains();
  void loadKeys();
});

onBeforeUnmount(() => {
  disposed = true;
  revealSequence += 1;
});
</script>
