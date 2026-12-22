<script setup lang="ts">
import type { FormInst, FormRules } from 'naive-ui';

import type { UserApiKeyApi } from '#/api/core';

import { computed, nextTick, reactive, ref, watch } from 'vue';

import {
  NButton,
  NDatePicker,
  NForm,
  NFormItem,
  NInput,
  NModal,
} from 'naive-ui';

import { createUserApiKeyApi } from '#/api/core';
import { $t } from '#/locales';

import { isFutureTimestamp, timestampToIso } from './api-key-utils';

defineOptions({ name: 'ApiKeyCreateModal' });

const props = defineProps<{
  show: boolean;
  userId?: number;
}>();

const emit = defineEmits<{
  created: [result: UserApiKeyApi.CreateUserApiKeyResult];
  'update:show': [value: boolean];
}>();

const DAY_MS = 24 * 60 * 60 * 1000;

const formRef = ref<FormInst | null>(null);
const saving = ref(false);
const form = reactive<{
  expiryTimestamp: null | number;
  name: string;
}>({
  expiryTimestamp: null,
  name: '',
});

const shortcuts = computed(() => ({
  [$t('page.profileApiKey.create.shortcut7d')]: () => Date.now() + 7 * DAY_MS,
  [$t('page.profileApiKey.create.shortcut30d')]: () => Date.now() + 30 * DAY_MS,
  [$t('page.profileApiKey.create.shortcut90d')]: () => Date.now() + 90 * DAY_MS,
}));

const rules = computed<FormRules>(() => ({
  name: [
    {
      validator: (_rule, value: string) => {
        const trimmed = (value ?? '').trim();
        if (!trimmed) {
          return new Error($t('page.profileApiKey.create.nameRequired'));
        }
        if (trimmed.length > 50) {
          return new Error($t('page.profileApiKey.create.nameTooLong'));
        }
        return true;
      },
      trigger: ['blur', 'input'],
    },
  ],
  expiryTimestamp: [
    {
      validator: (_rule, value: null | number) =>
        value === null || value === undefined || isFutureTimestamp(value)
          ? true
          : new Error($t('page.profileApiKey.create.expiryFuture')),
      trigger: ['change', 'blur'],
    },
  ],
}));

watch(
  () => props.show,
  (visible) => {
    if (!visible) return;
    form.name = '';
    form.expiryTimestamp = null;
    nextTick(() => formRef.value?.restoreValidation());
  },
);

async function handleSubmit() {
  if (saving.value) return;
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }

  saving.value = true;
  try {
    const params: UserApiKeyApi.CreateUserApiKeyParams = {
      name: form.name.trim(),
      expiry_date: timestampToIso(form.expiryTimestamp),
    };
    if (props.userId !== undefined) {
      params.user_id = props.userId;
    }
    const result = await createUserApiKeyApi(params);
    emit('created', result);
    emit('update:show', false);
  } catch {
    // 后端业务/网络错误已由全局错误拦截器提示，保留弹窗供用户调整后重试
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="$t('page.profileApiKey.create.title')"
    style="width: min(480px, calc(100vw - 32px))"
    :mask-closable="!saving"
    @update:show="emit('update:show', $event)"
  >
    <NForm ref="formRef" :model="form" :rules="rules" label-placement="top">
      <NFormItem :label="$t('page.profileApiKey.create.nameLabel')" path="name">
        <NInput
          v-model:value="form.name"
          :maxlength="50"
          :placeholder="$t('page.profileApiKey.create.namePlaceholder')"
        />
      </NFormItem>
      <NFormItem
        :label="$t('page.profileApiKey.create.expiryLabel')"
        path="expiryTimestamp"
      >
        <NDatePicker
          v-model:value="form.expiryTimestamp"
          type="datetime"
          clearable
          class="w-full"
          :shortcuts="shortcuts"
          :placeholder="$t('page.profileApiKey.create.expiryPlaceholder')"
        />
      </NFormItem>
    </NForm>
    <template #footer>
      <div class="flex justify-end gap-2">
        <NButton :disabled="saving" @click="emit('update:show', false)">
          {{ $t('page.profileApiKey.create.cancel') }}
        </NButton>
        <NButton type="primary" :loading="saving" @click="handleSubmit">
          {{ $t('page.profileApiKey.create.submit') }}
        </NButton>
      </div>
    </template>
  </NModal>
</template>
