<script setup lang="ts">
import type { FormInst, FormRules } from 'naive-ui';

import type { UserApiKeyApi } from '#/api/core';

import { computed, nextTick, reactive, ref, watch } from 'vue';

import {
  NAlert,
  NButton,
  NDatePicker,
  NForm,
  NFormItem,
  NModal,
} from 'naive-ui';

import { message } from '#/adapter/naive';
import { renewUserApiKeyApi } from '#/api/core';
import { $t } from '#/locales';

import { isFutureTimestamp, timestampToIso } from './api-key-utils';

defineOptions({ name: 'ApiKeyRenewModal' });

const props = defineProps<{
  apiKey: null | UserApiKeyApi.UserApiKey;
  show: boolean;
}>();

const emit = defineEmits<{
  renewed: [];
  'update:show': [value: boolean];
}>();

const DAY_MS = 24 * 60 * 60 * 1000;

const formRef = ref<FormInst | null>(null);
const saving = ref(false);
const form = reactive<{
  expiryTimestamp: null | number;
}>({
  expiryTimestamp: null,
});

const shortcuts = computed(() => ({
  [$t('page.profileApiKey.create.shortcut7d')]: () => Date.now() + 7 * DAY_MS,
  [$t('page.profileApiKey.create.shortcut30d')]: () => Date.now() + 30 * DAY_MS,
  [$t('page.profileApiKey.create.shortcut90d')]: () => Date.now() + 90 * DAY_MS,
}));

const rules = computed<FormRules>(() => ({
  expiryTimestamp: [
    {
      validator: (_rule, value: null | number) => {
        if (value === null || value === undefined) {
          return new Error($t('page.profileApiKey.renew.expiryRequired'));
        }
        return isFutureTimestamp(value)
          ? true
          : new Error($t('page.profileApiKey.renew.expiryFuture'));
      },
      trigger: ['change', 'blur'],
    },
  ],
}));

watch(
  () => props.show,
  (visible) => {
    if (!visible) return;
    const currentExpiry = props.apiKey?.expiry_date
      ? new Date(props.apiKey.expiry_date).getTime()
      : null;
    form.expiryTimestamp =
      currentExpiry && currentExpiry > Date.now()
        ? currentExpiry
        : Date.now() + 30 * DAY_MS;
    nextTick(() => formRef.value?.restoreValidation());
  },
);

async function handleSubmit() {
  if (saving.value || !props.apiKey) return;
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }

  const expiryDate = timestampToIso(form.expiryTimestamp);
  if (!expiryDate) return;

  saving.value = true;
  try {
    await renewUserApiKeyApi(props.apiKey.prefix, { expiry_date: expiryDate });
    message.success($t('page.profileApiKey.messages.renewed'));
    emit('renewed');
    emit('update:show', false);
  } catch {
    // 全局错误拦截器已提示，保留弹窗供用户修改后重试
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="$t('page.profileApiKey.renew.title')"
    style="width: min(480px, calc(100vw - 32px))"
    :mask-closable="!saving"
    @update:show="emit('update:show', $event)"
  >
    <NAlert type="info" :bordered="false" class="mb-4">
      {{ $t('page.profileApiKey.renew.description') }}
    </NAlert>
    <NForm ref="formRef" :model="form" :rules="rules" label-placement="top">
      <NFormItem
        :label="$t('page.profileApiKey.renew.expiryLabel')"
        path="expiryTimestamp"
      >
        <NDatePicker
          v-model:value="form.expiryTimestamp"
          type="datetime"
          clearable
          class="w-full"
          :shortcuts="shortcuts"
          :placeholder="$t('page.profileApiKey.renew.expiryPlaceholder')"
        />
      </NFormItem>
    </NForm>
    <template #footer>
      <div class="flex justify-end gap-2">
        <NButton :disabled="saving" @click="emit('update:show', false)">
          {{ $t('page.profileApiKey.renew.cancel') }}
        </NButton>
        <NButton type="primary" :loading="saving" @click="handleSubmit">
          {{ $t('page.profileApiKey.renew.submit') }}
        </NButton>
      </div>
    </template>
  </NModal>
</template>
