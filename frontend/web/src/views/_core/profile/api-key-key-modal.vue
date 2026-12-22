<script setup lang="ts">
import { NAlert, NButton, NModal } from 'naive-ui';

import { message } from '#/adapter/naive';
import { $t } from '#/locales';

defineOptions({ name: 'ApiKeyKeyModal' });

const props = defineProps<{
  apiKey: string;
  show: boolean;
  title: string;
}>();

const emit = defineEmits<{
  'update:show': [value: boolean];
}>();

function copyWithExecCommand(text: string): boolean {
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.style.position = 'fixed';
  textarea.style.opacity = '0';
  document.body.append(textarea);
  textarea.select();
  try {
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    textarea.remove();
  }
}

async function handleCopy() {
  let copied = false;
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(props.apiKey);
      copied = true;
    } catch {
      copied = false;
    }
  }
  if (!copied) copied = copyWithExecCommand(props.apiKey);
  if (copied) {
    message.success($t('page.profileApiKey.messages.copied'));
  } else {
    message.error($t('page.profileApiKey.messages.copyFailed'));
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="title"
    style="width: min(560px, calc(100vw - 32px))"
    @update:show="emit('update:show', $event)"
  >
    <NAlert type="warning" :bordered="false" class="mb-4">
      {{ $t('page.profileApiKey.keyModal.tip') }}
    </NAlert>
    <div class="select-all break-all rounded-md bg-muted p-3 font-mono text-sm">
      {{ apiKey }}
    </div>
    <template #footer>
      <div class="flex justify-end gap-2">
        <NButton @click="emit('update:show', false)">
          {{ $t('page.profileApiKey.keyModal.close') }}
        </NButton>
        <NButton type="primary" @click="handleCopy">
          {{ $t('page.profileApiKey.keyModal.copy') }}
        </NButton>
      </div>
    </template>
  </NModal>
</template>
