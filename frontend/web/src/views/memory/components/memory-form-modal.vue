<template>
  <NModal
    :show="show"
    preset="card"
    :title="
      memory
        ? $t('page.memory.form.editTitle')
        : $t('page.memory.form.createTitle')
    "
    style="width: min(860px, calc(100vw - 32px))"
    :closable="!saving"
    :mask-closable="!saving"
    @update:show="emit('update:show', $event)"
  >
    <NAlert
      v-if="memory && !lockValid"
      type="warning"
      :bordered="false"
      class="mb-4"
    >
      {{ $t('page.memory.messages.editLockLostTip') }}
    </NAlert>
    <NForm
      ref="formRef"
      :model="form"
      :rules="rules"
      label-placement="top"
    >
      <NFormItem :label="$t('page.memory.form.titleLabel')" path="title">
        <NInput
          v-model:value="form.title"
          maxlength="200"
          show-count
          :placeholder="$t('page.memory.form.titlePlaceholder')"
        />
      </NFormItem>
      <NFormItem :label="$t('page.memory.form.platformLabel')" path="platform">
        <NInput
          v-model:value="form.platform"
          maxlength="128"
          show-count
          :placeholder="$t('page.memory.form.platformPlaceholder')"
        />
      </NFormItem>
      <NFormItem :label="$t('page.memory.form.tagsLabel')" path="tags">
        <NSelect
          v-model:value="form.tags"
          multiple
          filterable
          tag
          :options="tagOptions"
          max-tag-count="responsive"
          :placeholder="$t('page.memory.form.tagsPlaceholder')"
        />
      </NFormItem>
      <NFormItem :label="$t('page.memory.form.contentLabel')" path="content">
        <NInput
          v-model:value="form.content"
          type="textarea"
          class="font-mono text-xs"
          :autosize="{ minRows: 12, maxRows: 26 }"
          :placeholder="$t('page.memory.form.contentPlaceholder')"
        />
      </NFormItem>
    </NForm>
    <template #footer>
      <div class="flex justify-end gap-2">
        <NButton :disabled="saving" @click="emit('update:show', false)">
          {{ $t('page.memory.actions.cancel') }}
        </NButton>
        <NButton
          type="primary"
          :loading="saving"
          :disabled="Boolean(memory) && !lockValid"
          @click="submit"
        >
          {{ $t('page.memory.actions.save') }}
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<script setup lang="ts">
import type { FormInst, FormRules, SelectOption } from 'naive-ui';

import type { MemoryDocument, SaveMemoryParams } from '#/api/memory';

import { reactive, ref, watch } from 'vue';

import {
  NAlert,
  NButton,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NSelect,
} from 'naive-ui';

import { $t } from '#/locales';

const props = withDefaults(
  defineProps<{
    lockValid?: boolean;
    memory?: MemoryDocument | null;
    saving?: boolean;
    show: boolean;
  }>(),
  {
    lockValid: true,
    memory: null,
    saving: false,
  },
);

const emit = defineEmits<{
  submit: [value: SaveMemoryParams];
  'update:show': [value: boolean];
}>();

const formRef = ref<FormInst | null>(null);
const form = reactive({
  content: '',
  platform: '',
  tags: [] as string[],
  title: '',
});

const tagOptions = ref<SelectOption[]>([]);

const rules: FormRules = {
  content: [
    {
      required: true,
      validator: (_rule, value: string) =>
        String(value ?? '').trim()
          ? true
          : new Error($t('page.memory.form.contentRequired')),
      trigger: ['blur', 'input'],
    },
  ],
  tags: [
    {
      validator: (_rule, value: string[]) => {
        const tags = value ?? [];
        if (
          tags.length > 20 ||
          tags.some((tag) => tag.length > 50)
        ) {
          return new Error($t('page.memory.form.tagsMax'));
        }
        return true;
      },
      trigger: ['change', 'blur'],
    },
  ],
  title: [
    {
      required: true,
      validator: (_rule, value: string) =>
        String(value ?? '').trim()
          ? true
          : new Error($t('page.memory.form.titleRequired')),
      trigger: ['blur', 'input'],
    },
    {
      max: 200,
      message: $t('page.memory.form.titleMax'),
      trigger: 'blur',
    },
  ],
};

watch(
  () => props.show,
  (visible) => {
    if (!visible) return;
    form.title = props.memory?.title ?? '';
    form.platform = props.memory?.platform ?? '';
    form.tags = [...(props.memory?.tags ?? [])];
    form.content = props.memory?.content ?? '';
    tagOptions.value = form.tags.map((tag) => ({ label: tag, value: tag }));
    formRef.value?.restoreValidation();
  },
);

async function submit() {
  if (props.saving) return;
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  emit('submit', {
    content: form.content,
    platform: form.platform.trim(),
    tags: form.tags.map((tag) => tag.trim()).filter(Boolean),
    title: form.title.trim(),
  });
}
</script>
