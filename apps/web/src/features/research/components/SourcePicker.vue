<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconLink, IconSearch, IconUpload } from '@tabler/icons-vue'
import { NAlert, NButton, NCheckbox, NEmpty, NInput, NModal, NTabPane, NTabs, NTag, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { ApiError } from '@/shared/api/client'

import {
  createLink,
  KIND_LABELS,
  searchWeb,
  SOURCE_ACCEPT,
  uploadSourceFile,
  useSources,
  type SearchResult,
  type Source,
  type SourceSummary,
} from '../api'

export interface PickedSource {
  id: string
  title: string
}

/** Choose sources for the assistant: saved ones, a new file or link, or web search results. */
const props = defineProps<{ show: boolean; workspaceId: string; selected: PickedSource[] }>()
const emit = defineEmits<{ 'update:show': [boolean]; pick: [PickedSource[]] }>()

const message = useMessage()
const queryClient = useQueryClient()
const q = ref('')
const chosen = ref<PickedSource[]>([])
const sources = useSources(
  () => props.workspaceId,
  () => ({ q: q.value }),
)
const fileInput = ref<HTMLInputElement>()
const busy = ref(false)
const linkUrl = ref('')
const query = ref('')
const results = ref<SearchResult[] | null>(null)
const searchError = ref('')
const searching = ref(false)

watch(
  () => props.show,
  (show) => {
    if (!show) return
    chosen.value = [...props.selected]
    void sources.refetch()
  },
)

const chosenIds = computed(() => new Set(chosen.value.map((s) => s.id)))

function toggle(source: { id: string; title: string }, on: boolean) {
  chosen.value = on
    ? [...chosen.value.filter((s) => s.id !== source.id), { id: source.id, title: source.title }]
    : chosen.value.filter((s) => s.id !== source.id)
}

function added(source: Source) {
  toggle(source, true)
  void queryClient.invalidateQueries({ queryKey: ['sources', props.workspaceId] })
  if (source.fetch_status === 'failed') message.warning(`「${source.title}」的正文未能读取：${source.fetch_error}。已保存摘要。`)
}

function errorText(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message : fallback
}

async function onFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  busy.value = true
  for (const file of files) {
    try {
      added(await uploadSourceFile(props.workspaceId, file))
    } catch (error) {
      message.error(`${file.name}：${errorText(error, '上传失败，请稍后重试')}`)
    }
  }
  busy.value = false
}

async function addLink() {
  if (!linkUrl.value.trim()) return
  busy.value = true
  try {
    added(await createLink(props.workspaceId, { url: linkUrl.value.trim(), title: '', snippet: '' }))
    linkUrl.value = ''
  } catch (error) {
    message.error(errorText(error, '保存链接失败，请稍后重试'))
  } finally {
    busy.value = false
  }
}

async function search() {
  if (!query.value.trim()) return
  searching.value = true
  searchError.value = ''
  try {
    results.value = (await searchWeb(props.workspaceId, query.value.trim())).results
  } catch (error) {
    results.value = null
    searchError.value = errorText(error, '搜索失败，请稍后重试')
  } finally {
    searching.value = false
  }
}

async function useResult(result: SearchResult) {
  busy.value = true
  try {
    const source = await createLink(props.workspaceId, { url: result.url, title: result.title, snippet: result.snippet })
    result.saved_source_id = source.id
    added(source)
  } catch (error) {
    message.error(errorText(error, '保存失败，请稍后重试'))
  } finally {
    busy.value = false
  }
}

function detail(source: SourceSummary) {
  return source.site ?? source.filename ?? KIND_LABELS[source.kind]
}

function confirm() {
  emit('pick', chosen.value)
  emit('update:show', false)
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    title="选择资料"
    style="width: min(720px, 94vw)"
    data-testid="source-picker"
    @update:show="(v: boolean) => emit('update:show', v)"
  >
    <NTabs type="line" animated>
      <NTabPane name="saved" tab="资料库">
        <div class="bar">
          <NInput v-model:value="q" size="small" clearable placeholder="按标题、网址或文件名查找" />
          <NButton size="small" secondary :loading="busy" @click="fileInput?.click()">
            <template #icon><IconUpload :size="16" /></template>
            上传文件
          </NButton>
          <input ref="fileInput" type="file" multiple hidden :accept="SOURCE_ACCEPT" @change="onFiles" />
        </div>
        <div class="bar">
          <NInput v-model:value="linkUrl" size="small" placeholder="粘贴网页链接，保存为资料" @keyup.enter="addLink" />
          <NButton size="small" secondary :loading="busy" @click="addLink">
            <template #icon><IconLink :size="16" /></template>
            保存链接
          </NButton>
        </div>
        <p class="tp-muted hint">支持 TXT、Markdown、PDF、DOCX 文件，以及公网上的网页。</p>
        <div class="list">
          <NEmpty v-if="sources.data.value?.items.length === 0" description="还没有资料" />
          <label v-for="source in sources.data.value?.items ?? []" :key="source.id" class="row">
            <NCheckbox :checked="chosenIds.has(source.id)" @update:checked="(on: boolean) => toggle(source, on)" />
            <span class="main">
              <span class="title">{{ source.title }}</span>
              <span class="tp-muted meta">
                {{ KIND_LABELS[source.kind] }} · {{ detail(source) }}
                <template v-if="source.excerpt_count"> · {{ source.excerpt_count }} 条摘录</template>
              </span>
            </span>
            <NTag v-if="source.fetch_status === 'failed'" size="small" type="warning" :bordered="false">正文未读取</NTag>
          </label>
        </div>
      </NTabPane>
      <NTabPane name="search" tab="联网搜索">
        <div class="bar">
          <NInput v-model:value="query" size="small" placeholder="输入搜索词" @keyup.enter="search" />
          <NButton size="small" type="primary" :loading="searching" @click="search">
            <template #icon><IconSearch :size="16" /></template>
            搜索
          </NButton>
        </div>
        <NAlert v-if="searchError" type="warning" :bordered="false" class="alert" data-testid="search-error">
          {{ searchError }}
        </NAlert>
        <div class="list">
          <NEmpty v-if="results && results.length === 0" description="没有找到结果，换个说法试试" />
          <div v-for="result in results ?? []" :key="result.url" class="row result">
            <span class="main">
              <a class="title" :href="result.url" target="_blank" rel="noopener noreferrer">{{ result.title }}</a>
              <span class="tp-muted meta">{{ result.url }}</span>
              <span v-if="result.snippet" class="snippet">{{ result.snippet }}</span>
            </span>
            <NButton
              size="small"
              :secondary="!chosenIds.has(result.saved_source_id ?? '')"
              :disabled="busy"
              @click="result.saved_source_id ? toggle({ id: result.saved_source_id, title: result.title }, true) : useResult(result)"
            >
              {{ chosenIds.has(result.saved_source_id ?? '') ? '已选' : '使用' }}
            </NButton>
          </div>
        </div>
      </NTabPane>
    </NTabs>
    <template #footer>
      <div class="footer">
        <span class="tp-muted">已选 {{ chosen.length }} 项（最多 10 项）</span>
        <NButton type="primary" :disabled="chosen.length > 10" @click="confirm">确定</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.bar {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}

.hint {
  margin: 0 0 8px;
  font-size: 12px;
}

.alert {
  margin-bottom: 8px;
}

.list {
  max-height: 46vh;
  overflow: auto;
}

.row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 4px;
  border-bottom: 1px solid var(--tp-border);
  cursor: pointer;
}

.row.result {
  cursor: default;
}

.main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.title {
  font-weight: 600;
  color: var(--tp-text);
  overflow-wrap: anywhere;
}

.meta {
  font-size: 12px;
  overflow-wrap: anywhere;
}

.snippet {
  font-size: 13px;
  color: var(--tp-text-muted);
}

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
