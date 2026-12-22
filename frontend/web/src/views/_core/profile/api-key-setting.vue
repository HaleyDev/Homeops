<script setup lang="ts">
import type { DataTableColumns, TagProps } from 'naive-ui';

import type { ApiKeyDisplayStatus } from './api-key-utils';

import type { UserApiKeyApi } from '#/api/core';

import { computed, h, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { useUserStore } from '@vben/stores';

import { NAlert, NButton, NDataTable, NEmpty, NSwitch, NTag } from 'naive-ui';

import { message } from '#/adapter/naive';
import {
  getUserApiKeyListApi,
  revealUserApiKeyApi,
  updateUserApiKeyStatusApi,
} from '#/api/core';
import { $t } from '#/locales';

import ApiKeyCreateModal from './api-key-create-modal.vue';
import ApiKeyKeyModal from './api-key-key-modal.vue';
import ApiKeyRenewModal from './api-key-renew-modal.vue';
import {
  formatExpiryDate,
  formatShortDateTime,
  getApiKeyDisplayStatus,
} from './api-key-utils';

defineOptions({ name: 'ProfileApiKeySetting' });

const userStore = useUserStore();

const currentUserId = computed(() => {
  const raw = userStore.userInfo?.userId;
  const id = Number(raw);
  return raw !== undefined && raw !== null && Number.isInteger(id) && id > 0
    ? id
    : undefined;
});

const apiKeys = ref<UserApiKeyApi.UserApiKey[]>([]);
const loading = ref(false);
const loadFailed = ref(false);
const switchingPrefixes = ref<string[]>([]);
const revealingPrefixes = ref<string[]>([]);

const createModalVisible = ref(false);
const renewModalVisible = ref(false);
const renewTarget = ref<null | UserApiKeyApi.UserApiKey>(null);

const keyModalVisible = ref(false);
const keyModalTitle = ref('');
const plainKey = ref('');

let loadSequence = 0;
let disposed = false;

const statusTagTypes: Record<ApiKeyDisplayStatus, TagProps['type']> = {
  active: 'success',
  disabled: 'default',
  expired: 'warning',
  unavailable: 'error',
};

const columns = computed<DataTableColumns<UserApiKeyApi.UserApiKey>>(() => [
  {
    key: 'name',
    title: $t('page.profileApiKey.columns.name'),
    ellipsis: { tooltip: true },
    width: 160,
  },
  {
    key: 'prefix',
    title: $t('page.profileApiKey.columns.prefix'),
    width: 100,
    render: (row) => h('span', { class: 'font-mono text-xs' }, row.prefix),
  },
  {
    key: 'status',
    title: $t('page.profileApiKey.columns.status'),
    width: 90,
    render: (row) => {
      const status = getApiKeyDisplayStatus(row);
      return h(
        NTag,
        { bordered: false, size: 'small', type: statusTagTypes[status] },
        { default: () => $t(`page.profileApiKey.status.${status}`) },
      );
    },
  },
  {
    key: 'is_active',
    title: $t('page.profileApiKey.columns.isActive'),
    width: 100,
    render: (row) =>
      h(NSwitch, {
        value: row.is_active,
        size: 'small',
        loading: switchingPrefixes.value.includes(row.prefix),
        disabled: switchingPrefixes.value.includes(row.prefix),
        'onUpdate:value': (checked: boolean) =>
          handleToggleStatus(row, checked),
      }),
  },
  {
    key: 'expiry_date',
    title: $t('page.profileApiKey.columns.expiryDate'),
    width: 130,
    render: (row) =>
      h(
        'span',
        { class: 'whitespace-nowrap font-mono text-xs' },
        formatExpiryDate(
          row.expiry_date,
          $t('page.profileApiKey.neverExpires'),
        ),
      ),
  },
  {
    key: 'created',
    title: $t('page.profileApiKey.columns.createdAt'),
    width: 120,
    render: (row) =>
      h(
        'span',
        { class: 'whitespace-nowrap font-mono text-xs' },
        formatShortDateTime(row.created),
      ),
  },
  {
    key: 'actions',
    title: $t('page.profileApiKey.columns.actions'),
    align: 'center',
    fixed: 'right',
    width: 190,
    render: (row) =>
      h('div', { class: 'flex items-center justify-center gap-3' }, [
        h(
          NButton,
          {
            size: 'small',
            text: true,
            type: 'primary',
            loading: revealingPrefixes.value.includes(row.prefix),
            onClick: () => handleReveal(row),
          },
          { default: () => $t('page.profileApiKey.actions.reveal') },
        ),
        h(
          NButton,
          {
            size: 'small',
            text: true,
            type: 'primary',
            onClick: () => openRenewModal(row),
          },
          { default: () => $t('page.profileApiKey.actions.renew') },
        ),
      ]),
  },
]);

watch(keyModalVisible, (visible) => {
  // 弹窗关闭后清空内存中的明文引用
  if (!visible) plainKey.value = '';
});

onMounted(() => loadList());

onBeforeUnmount(() => {
  disposed = true;
  loadSequence += 1;
});

async function loadList() {
  const sequence = ++loadSequence;
  loading.value = true;
  loadFailed.value = false;
  try {
    const list = await getUserApiKeyListApi(
      currentUserId.value !== undefined
        ? { user_id: currentUserId.value }
        : undefined,
    );
    if (disposed || sequence !== loadSequence) return;
    apiKeys.value = list;
  } catch {
    if (disposed || sequence !== loadSequence) return;
    loadFailed.value = true;
  } finally {
    if (!disposed && sequence === loadSequence) loading.value = false;
  }
}

function openRenewModal(row: UserApiKeyApi.UserApiKey) {
  renewTarget.value = row;
  renewModalVisible.value = true;
}

function handleCreated(result: UserApiKeyApi.CreateUserApiKeyResult) {
  plainKey.value = result.api_key;
  keyModalTitle.value = $t('page.profileApiKey.keyModal.createdTitle');
  keyModalVisible.value = true;
  loadList();
}

function handleRenewed() {
  loadList();
}

async function handleToggleStatus(
  row: UserApiKeyApi.UserApiKey,
  checked: boolean,
) {
  if (switchingPrefixes.value.includes(row.prefix)) return;
  switchingPrefixes.value = [...switchingPrefixes.value, row.prefix];
  try {
    const updated = await updateUserApiKeyStatusApi(row.prefix, {
      is_active: checked,
    });
    if (disposed) return;
    apiKeys.value = apiKeys.value.map((item) =>
      item.prefix === row.prefix ? updated : item,
    );
    message.success(
      checked
        ? $t('page.profileApiKey.messages.enabled')
        : $t('page.profileApiKey.messages.disabled'),
    );
  } catch {
    // 受控 NSwitch 绑定 row.is_active，失败后自动回退显示；错误由全局拦截器提示
  } finally {
    if (!disposed) {
      switchingPrefixes.value = switchingPrefixes.value.filter(
        (prefix) => prefix !== row.prefix,
      );
    }
  }
}

async function handleReveal(row: UserApiKeyApi.UserApiKey) {
  if (revealingPrefixes.value.includes(row.prefix)) return;
  revealingPrefixes.value = [...revealingPrefixes.value, row.prefix];
  try {
    const result = await revealUserApiKeyApi(row.prefix);
    if (disposed) return;
    plainKey.value = result.api_key;
    keyModalTitle.value = $t('page.profileApiKey.keyModal.revealTitle');
    keyModalVisible.value = true;
  } catch {
    // 解密失败等异常已由全局错误拦截器提示
  } finally {
    if (!disposed) {
      revealingPrefixes.value = revealingPrefixes.value.filter(
        (prefix) => prefix !== row.prefix,
      );
    }
  }
}
</script>

<template>
  <div>
    <div class="mb-4 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h2 class="text-base font-semibold">
          {{ $t('page.profileApiKey.title') }}
        </h2>
        <p class="mt-1 text-sm text-muted-foreground">
          {{ $t('page.profileApiKey.description') }}
        </p>
      </div>
      <div class="flex gap-2">
        <NButton :loading="loading" @click="loadList">
          {{ $t('page.profileApiKey.refresh') }}
        </NButton>
        <NButton type="primary" @click="createModalVisible = true">
          {{ $t('page.profileApiKey.apply') }}
        </NButton>
      </div>
    </div>

    <NAlert
      v-if="loadFailed"
      type="error"
      class="mb-4"
      :title="$t('page.profileApiKey.loadFailed')"
    >
      <NButton size="small" class="mt-2" @click="loadList">
        {{ $t('page.profileApiKey.refresh') }}
      </NButton>
    </NAlert>

    <NDataTable
      size="small"
      :columns="columns"
      :data="apiKeys"
      :loading="loading"
      :row-key="(row: UserApiKeyApi.UserApiKey) => row.prefix"
      :pagination="{ pageSize: 10 }"
      :scroll-x="890"
    >
      <template #empty>
        <NEmpty :description="$t('page.profileApiKey.empty')" />
      </template>
    </NDataTable>

    <ApiKeyCreateModal
      v-model:show="createModalVisible"
      :user-id="currentUserId"
      @created="handleCreated"
    />
    <ApiKeyRenewModal
      v-model:show="renewModalVisible"
      :api-key="renewTarget"
      @renewed="handleRenewed"
    />
    <ApiKeyKeyModal
      v-model:show="keyModalVisible"
      :title="keyModalTitle"
      :api-key="plainKey"
    />
  </div>
</template>
