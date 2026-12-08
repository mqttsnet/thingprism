<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconExternalLink, IconQuote, IconRefresh, IconTrash } from '@tabler/icons-vue'
import { NAlert, NButton, NDrawer, NDrawerContent, NInput, NPopconfirm, NSpin, NTag, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { ApiError } from '@/shared/api/client'
import { formatTime } from '@/shared/lib/format'

import {
  createExcerpt,
  deleteExcerpt,
  deleteSource,
  KIND_LABELS,
  refreshSource,
  updateSource,
  useSource,
  type Source,
} from '../api'

/** One source: its text, where it came from, and the passages chosen for citing. */
const props = defineProps<{ workspaceId: string; sourceId: string | null; canEdit: boolean }>()
const emit = defineEmits<{ close: [] }>()

const message = useMessage()
const queryClient = useQueryClient()
const source = useSource(
  () => props.workspaceId,
  () => props.sourceId,
)
const title = ref('')
const note = ref('')
const range = ref<{ start: number; end: number; text: string } | null>(null)
const contentEl = ref<HTMLElement>()
const refreshing = ref(false)

watch(
  () => source.data.value,
  (value) => {
    title.value = value?.title ?? ''
    range.value = null
  },
)

const data = computed(() => source.data.value)

function setData(value: Source) {
  queryClient.setQueryData(['source', props.workspaceId, value.id], value)
  void queryClient.invalidateQueries({ queryKey: ['sources', props.workspaceId] })
}

function fail(error: unknown, fallback: string) {
  message.error(error instanceof ApiError ? error.message : fallback)
}

async function saveTitle() {
  const value = data.value
  if (!value || !title.value.trim() || title.value.trim() === value.title) return
  try {
    setData(await updateSource(props.workspaceId, value.id, title.value.trim()))
  } catch (error) {
    fail(error, '保存标题失败')
  }
}

async function refresh() {
  const value = data.value
  if (!value) return
  refreshing.value = true
  try {
    const updated = await refreshSource(props.workspaceId, value.id)
    setData(updated)
    if (updated.fetch_status === 'ok') message.success('已重新读取网页')
    else message.warning(`重新读取失败：${updated.fetch_error}。已保留原来的内容`)
  } catch (error) {
    fail(error, '重新读取失败，请稍后重试')
  } finally {
    refreshing.value = false
  }
}

/** Character offsets of the selection inside the text (in code points, as the server counts). */
function onSelect() {
  const selection = globalThis.getSelection()
  const node = contentEl.value?.firstChild
  const text = data.value?.content ?? ''
  if (!selection || selection.rangeCount === 0 || !node || selection.isCollapsed) {
    range.value = null
    return
  }
  const r = selection.getRangeAt(0)
  if (r.startContainer !== node || r.endContainer !== node) {
    range.value = null
    return
  }
  const start = Array.from(text.slice(0, r.startOffset)).length
  const end = Array.from(text.slice(0, r.endOffset)).length
  const picked = Array.from(text).slice(start, end).join('')
  range.value = picked.trim() ? { start, end, text: picked } : null
}

async function addExcerpt() {
  const value = data.value
  if (!value || !range.value) return
  try {
    await createExcerpt(props.workspaceId, value.id, { start: range.value.start, end: range.value.end, note: note.value })
    note.value = ''
    range.value = null
    globalThis.getSelection()?.removeAllRanges()
    await source.refetch()
    void queryClient.invalidateQueries({ queryKey: ['sources', props.workspaceId] })
    message.success('已摘录。AI 会优先读取摘录的段落')
  } catch (error) {
    fail(error, '摘录失败')
  }
}

async function removeExcerpt(excerptId: string) {
  const value = data.value
  if (!value) return
  try {
    await deleteExcerpt(props.workspaceId, value.id, excerptId)
    await source.refetch()
  } catch (error) {
    fail(error, '删除失败')
  }
}

async function remove() {
  const value = data.value
  if (!value) return
  try {
    await deleteSource(props.workspaceId, value.id)
    void queryClient.invalidateQueries({ queryKey: ['sources', props.workspaceId] })
    emit('close')
  } catch (error) {
    fail(error, '删除失败')
  }
}
</script>

<template>
  <NDrawer :show="!!sourceId" :width="640" placement="right" @update:show="(show: boolean) => !show && emit('close')">
    <NDrawerContent closable :native-scrollbar="false" data-testid="source-drawer">
      <template #header>
        <NInput
          v-if="data && canEdit"
          v-model:value="title"
          size="small"
          maxlength="300"
          :input-props="{ 'aria-label': '资料标题' }"
          @blur="saveTitle"
          @keyup.enter="saveTitle"
        />
        <span v-else>{{ data?.title ?? '资料' }}</span>
      </template>
      <NSpin :show="source.isLoading.value">
        <template v-if="data">
          <div class="meta">
            <NTag size="small" :bordered="false">{{ KIND_LABELS[data.kind] }}</NTag>
            <a v-if="data.url" :href="data.url" target="_blank" rel="noopener noreferrer" class="origin">
              {{ data.site ?? data.url }} <IconExternalLink :size="14" />
            </a>
            <span v-if="data.filename" class="tp-muted">{{ data.filename }}</span>
            <span class="tp-muted">{{ data.char_count }} 字</span>
            <span v-if="data.fetched_at" class="tp-muted">读取于 {{ formatTime(data.fetched_at) }}</span>
          </div>
          <NAlert v-if="data.fetch_status === 'failed'" type="warning" :bordered="false" class="alert" data-testid="fetch-error">
            正文未能读取：{{ data.fetch_error }}
            {{ data.fetched_at ? '下面是上次读取的内容。' : data.content ? '下面是搜索结果里的摘要。' : '' }}
          </NAlert>
          <NAlert v-if="data.content_truncated" type="info" :bordered="false" class="alert">
            内容较长，只保存了前 20 万字。
          </NAlert>
          <div v-if="canEdit" class="tools">
            <NButton v-if="data.kind === 'link'" size="small" secondary :loading="refreshing" @click="refresh">
              <template #icon><IconRefresh :size="16" /></template>
              重新读取
            </NButton>
            <NPopconfirm @positive-click="remove">
              <template #trigger>
                <NButton size="small" secondary>
                  <template #icon><IconTrash :size="16" /></template>
                  删除资料
                </NButton>
              </template>
              删除这份资料？已经引用它的对话会保留标题和链接。
            </NPopconfirm>
          </div>

          <h4>正文</h4>
          <p v-if="canEdit" class="tp-muted hint">选中一段文字可以摘录。有摘录时，AI 只读取摘录的段落。</p>
          <div ref="contentEl" class="content" data-testid="source-content" @mouseup="onSelect" @keyup="onSelect">{{ data.content || '（没有内容）' }}</div>
          <div v-if="canEdit && range" class="excerpt-bar">
            <NInput v-model:value="note" size="small" maxlength="500" placeholder="备注（可选）" />
            <NButton size="small" type="primary" @click="addExcerpt">
              <template #icon><IconQuote :size="16" /></template>
              摘录选中的 {{ Array.from(range.text).length }} 字
            </NButton>
          </div>

          <h4>摘录（{{ data.excerpts.length }}）</h4>
          <p v-if="!data.excerpts.length" class="tp-muted hint">还没有摘录。</p>
          <ul class="excerpts">
            <li v-for="excerpt in data.excerpts" :key="excerpt.id" data-testid="excerpt">
              <blockquote>{{ excerpt.text }}</blockquote>
              <div class="excerpt-meta tp-muted">
                <span v-if="excerpt.note">备注：{{ excerpt.note }}</span>
                <NButton v-if="canEdit" size="tiny" quaternary @click="removeExcerpt(excerpt.id)">删除</NButton>
              </div>
            </li>
          </ul>
        </template>
      </NSpin>
    </NDrawerContent>
  </NDrawer>
</template>

<style scoped>
.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 13px;
}

.origin {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  color: var(--tp-secondary);
  overflow-wrap: anywhere;
}

.alert {
  margin-bottom: 12px;
}

.tools {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

h4 {
  margin: 16px 0 6px;
}

.hint {
  margin: 0 0 6px;
  font-size: 12px;
}

.content {
  max-height: 46vh;
  overflow: auto;
  padding: 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 14px;
  line-height: 1.8;
}

.excerpt-bar {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.excerpts {
  margin: 0;
  padding: 0;
  list-style: none;
}

.excerpts li {
  margin-bottom: 8px;
}

blockquote {
  margin: 0;
  padding: 4px 10px;
  border-left: 3px solid var(--tp-secondary);
  white-space: pre-wrap;
  font-size: 14px;
}

.excerpt-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}
</style>
