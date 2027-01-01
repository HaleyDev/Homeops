<template>
  <NModal
    :show="show"
    preset="card"
    title="Skill 文档预览"
    style="width: min(960px, 94vw)"
    @update:show="handleShowChange"
  >
    <div v-if="skill" class="mb-4 flex flex-wrap items-center gap-2 text-sm">
      <span class="break-all font-mono font-medium">{{ skill.name }}</span>
      <NTag size="small" :type="skill.current_version ? 'success' : 'warning'">
        {{
          skill.current_version
            ? `${skill.kind === 'builtin' ? '内置版本' : '发布版本'} ${skill.current_version}`
            : '无发布版本'
        }}
      </NTag>
      <span class="text-muted-foreground font-mono">SKILL.md</span>
    </div>

    <NSpin :show="loading">
      <div class="min-h-[280px]">
        <NAlert v-if="error" type="error" :bordered="false">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <span>{{ error }}</span>
            <NButton size="small" @click="loadPreview">重新加载</NButton>
          </div>
        </NAlert>
        <NEmpty
          v-else-if="!loading && !documentBody.trim()"
          description="文档内容为空"
          class="py-16"
        />
        <article
          v-else-if="documentBody"
          class="skill-markdown"
          v-html="renderedContent"
        ></article>
      </div>
    </NSpin>
  </NModal>
</template>

<script setup lang="ts">
import type { Skill } from '#/api/skill-hub';

import MarkdownIt from 'markdown-it';
import { computed, onBeforeUnmount, ref, watch } from 'vue';

import { NAlert, NButton, NEmpty, NModal, NSpin, NTag } from 'naive-ui';

import { getPublishedSkillMarkdownApi } from '#/api/skill-hub';

const props = defineProps<{
  show: boolean;
  skill: Skill | null;
}>();

const emit = defineEmits<{
  'update:show': [value: boolean];
}>();

const markdown = new MarkdownIt({
  html: false,
  linkify: true,
});
const content = ref('');
const loading = ref(false);
const error = ref('');
let loadSequence = 0;

const documentBody = computed(() => stripSkillFrontmatter(content.value));
const renderedContent = computed(() => markdown.render(documentBody.value));

watch(
  () => [props.show, props.skill?.name, props.skill?.current_version] as const,
  ([show]) => {
    if (show) {
      void loadPreview();
    } else {
      clearPreview();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  loadSequence += 1;
});

function stripSkillFrontmatter(text: string) {
  // frontmatter 是 Skill 元数据，预览时只渲染 Markdown 正文。
  return text.replace(/^---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/, '');
}

function handleShowChange(show: boolean) {
  emit('update:show', show);
}

function clearPreview() {
  loadSequence += 1;
  content.value = '';
  loading.value = false;
  error.value = '';
}

async function loadPreview() {
  const skill = props.skill;
  const sequence = ++loadSequence;
  content.value = '';
  error.value = '';
  if (!skill || skill.status !== 'ready' || !skill.current_version) {
    loading.value = false;
    error.value = '当前没有可预览的发布版本';
    return;
  }

  loading.value = true;
  try {
    const result = await getPublishedSkillMarkdownApi(skill.name);
    if (sequence !== loadSequence) return;
    content.value = result;
  } catch {
    if (sequence !== loadSequence) return;
    error.value = '文档加载失败，请稍后重试';
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}
</script>

<style scoped>
.skill-markdown {
  max-height: 68vh;
  padding: 4px 8px 20px 4px;
  overflow-y: auto;
  font-size: 14px;
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.skill-markdown :deep(> :first-child) {
  margin-top: 0;
}

.skill-markdown :deep(h1),
.skill-markdown :deep(h2),
.skill-markdown :deep(h3),
.skill-markdown :deep(h4) {
  margin: 1.5em 0 0.75em;
  font-weight: 600;
  line-height: 1.35;
}

.skill-markdown :deep(h1) {
  font-size: 1.65em;
}

.skill-markdown :deep(h2) {
  font-size: 1.4em;
}

.skill-markdown :deep(h3) {
  font-size: 1.2em;
}

.skill-markdown :deep(p),
.skill-markdown :deep(ul),
.skill-markdown :deep(ol),
.skill-markdown :deep(blockquote),
.skill-markdown :deep(pre),
.skill-markdown :deep(table) {
  margin: 0.85em 0;
}

.skill-markdown :deep(ul),
.skill-markdown :deep(ol) {
  padding-left: 1.75em;
}

.skill-markdown :deep(ul) {
  list-style: disc;
}

.skill-markdown :deep(ol) {
  list-style: decimal;
}

.skill-markdown :deep(a) {
  color: var(--el-color-primary);
  text-decoration: underline;
}

.skill-markdown :deep(blockquote) {
  padding-left: 1em;
  color: var(--el-text-color-secondary);
  border-left: 3px solid var(--el-border-color);
}

.skill-markdown :deep(code) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 0.9em;
}

.skill-markdown :deep(:not(pre) > code) {
  padding: 0.15em 0.35em;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

.skill-markdown :deep(pre) {
  padding: 16px;
  overflow-x: auto;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.skill-markdown :deep(pre code) {
  display: block;
  white-space: pre;
}

.skill-markdown :deep(table) {
  width: 100%;
  border-collapse: collapse;
}

.skill-markdown :deep(th),
.skill-markdown :deep(td) {
  padding: 8px 12px;
  text-align: left;
  border: 1px solid var(--el-border-color);
}

.skill-markdown :deep(img) {
  max-width: 100%;
}
</style>
