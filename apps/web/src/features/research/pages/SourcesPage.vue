<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconLink, IconNote, IconSearch, IconUpload } from '@tabler/icons-vue'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NInput,
  NModal,
  NSelect,
  NTabPane,
  NTabs,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { errorText } from '@/shared/api/client'
import { formatTime } from '@/shared/lib/format'
import { takeHandOff } from '@/shared/lib/handoff'
import PageHeader from '@/shared/ui/PageHeader.vue'

import {
  createLink,
  createNote,
  KIND_LABELS,
  searchWeb,
  SOURCE_ACCEPT,
  uploadSourceFile,
  useSources,
  type SearchResult,
  type Source,
  type SourceKind,
} from '../api'
import { SOURCE_UPLOAD_HANDOFF } from '../commands'
import SourceDrawer from '../components/SourceDrawer.vue'

const { workspaceId, workspace, canEdit } = useWorkspace()
const message = useMessage()
const queryClient = useQueryClient()

const q = ref('')
// NSelect treats null as "nothing selected", so "all kinds" is its own value.
const kind = ref<SourceKind | 'all'>('all')
const sources = useSources(workspaceId, () => ({ q: q.value, kind: kind.value === 'all' ? null : kind.value }))
const openId = ref<string | null>(null)
const kindOptions = [
  { label: '全部类型', value: 'all' },
  ...Object.entries(KIND_LABELS).map(([value, label]) => ({ label, value })),
]

const fileInput = ref<HTMLInputElement>()
const busy = ref(false)
/** Only file uploads spin the 上传文件 button; saving a link or a note has its own dialog button. */
const uploading = ref(false)
const dialog = ref<'link' | 'note' | null>(null)
const linkUrl = ref('')
const noteTitle = ref('')
const noteText = ref('')

const query = ref('')
const results = ref<SearchResult[] | null>(null)
const searchError = ref('')
const searching = ref(false)

const items = computed(() => sources.data.value?.items ?? [])

function created(source: Source) {
  void queryClient.invalidateQueries({ queryKey: ['sources', workspaceId.value] })
  if (source.fetch_status === 'failed') message.warning(`已保存，但正文未能读取：${source.fetch_error}`)
  else message.success('已保存为资料')
  openId.value = source.id
}

async function onFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  await uploadFiles(files)
}

async function uploadFiles(files: File[]) {
  uploading.value = true
  let last: Source | null = null
  for (const file of files) {
    try {
      last = await uploadSourceFile(workspaceId.value, file)
    } catch (error) {
      message.error(`${file.name}：${errorText(error, '上传失败')}`)
    }
  }
  uploading.value = false
  if (last) created(last)
}

// The 新建 menu and ⌘K open this page with ?new=link|note, ?upload (files handed off) or ?open=<id>.
const route = useRoute()
const router = useRouter()
watch(
  () => [route.query.new, route.query.upload, route.query.open] as const,
  async ([create, upload, open]) => {
    if (!create && !upload && !open) return
    if (create === 'link' || create === 'note') dialog.value = create
    if (typeof open === 'string') openId.value = open
    const files = upload ? takeHandOff(SOURCE_UPLOAD_HANDOFF) : []
    await router.replace({ query: { ...route.query, new: undefined, upload: undefined, open: undefined } })
    if (files.length) await uploadFiles(files)
  },
  { immediate: true },
)

async function saveLink() {
  if (!linkUrl.value.trim()) return
  busy.value = true
  try {
    created(await createLink(workspaceId.value, { url: linkUrl.value.trim(), title: '', snippet: '' }))
    dialog.value = null
    linkUrl.value = ''
  } catch (error) {
    message.error(errorText(error, '保存失败，请稍后重试'))
  } finally {
    busy.value = false
  }
}

async function saveNote() {
  if (!noteTitle.value.trim() || !noteText.value.trim()) return
  busy.value = true
  try {
    created(await createNote(workspaceId.value, { title: noteTitle.value.trim(), text: noteText.value }))
    dialog.value = null
    noteTitle.value = ''
    noteText.value = ''
  } catch (error) {
    message.error(errorText(error, '保存失败，请稍后重试'))
  } finally {
    busy.value = false
  }
}

async function search() {
  if (!query.value.trim()) return
  searching.value = true
  searchError.value = ''
  try {
    results.value = (await searchWeb(workspaceId.value, query.value.trim())).results
  } catch (error) {
    results.value = null
    searchError.value = errorText(error, '搜索失败，请稍后重试')
  } finally {
    searching.value = false
  }
}

async function saveResult(result: SearchResult) {
  if (result.saved_source_id) {
    openId.value = result.saved_source_id
    return
  }
  busy.value = true
  try {
    const source = await createLink(workspaceId.value, { url: result.url, title: result.title, snippet: result.snippet })
    result.saved_source_id = source.id
    created(source)
  } catch (error) {
    message.error(errorText(error, '保存失败，请稍后重试'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <PageHeader title="资料" :trail="[workspace?.name ?? '', '素材库']">
    <template v-if="canEdit" #actions>
      <NButton secondary @click="dialog = 'note'">
        <template #icon><IconNote :size="18" stroke="1.7" /></template>
        写笔记
      </NButton>
      <NButton secondary :loading="uploading" @click="fileInput?.click()">
        <template #icon><IconUpload :size="18" stroke="1.7" /></template>
        上传文件
      </NButton>
      <input ref="fileInput" type="file" multiple hidden :accept="SOURCE_ACCEPT" @change="onFiles" />
      <NButton type="primary" @click="dialog = 'link'">
        <template #icon><IconLink :size="18" stroke="1.7" /></template>
        保存网页
      </NButton>
    </template>
  </PageHeader>

  <NCard>
    <NTabs type="line" animated>
      <NTabPane name="library" tab="资料库">
        <div class="filters">
          <NInput v-model:value="q" clearable placeholder="按标题、网址或文件名查找" class="search" />
          <NSelect v-model:value="kind" :options="kindOptions" class="kind" />
        </div>
        <NEmpty v-if="sources.isSuccess.value && !items.length" description="还没有资料。可以保存网页、上传 TXT / Markdown / PDF / DOCX 文件，或者写笔记。" />
        <ul class="list">
          <li v-for="source in items" :key="source.id">
            <button type="button" class="row" data-testid="source-row" @click="openId = source.id">
              <span class="main">
                <span class="title">{{ source.title }}</span>
                <span class="tp-muted meta">
                  {{ KIND_LABELS[source.kind] }} · {{ source.site ?? source.filename ?? `${source.char_count} 字` }}
                  · {{ formatTime(source.updated_at) }}
                  <template v-if="source.created_by_name"> · {{ source.created_by_name }}</template>
                </span>
                <span class="preview">{{ source.preview }}</span>
              </span>
              <span class="tags">
                <NTag v-if="source.fetch_status === 'failed'" size="small" type="warning" :bordered="false">正文未读取</NTag>
                <NTag v-if="source.excerpt_count" size="small" type="info" :bordered="false">{{ source.excerpt_count }} 条摘录</NTag>
              </span>
            </button>
          </li>
        </ul>
      </NTabPane>
      <NTabPane v-if="canEdit" name="search" tab="联网搜索">
        <div class="filters">
          <NInput v-model:value="query" placeholder="输入搜索词" class="search" @keyup.enter="search" />
          <NButton type="primary" :loading="searching" @click="search">
            <template #icon><IconSearch :size="16" /></template>
            搜索
          </NButton>
        </div>
        <NAlert v-if="searchError" type="warning" :bordered="false" class="alert" data-testid="search-error">{{ searchError }}</NAlert>
        <NEmpty v-if="results && !results.length" description="没有找到结果，换个说法试试" />
        <ul class="list">
          <li v-for="result in results ?? []" :key="result.url" class="row static" data-testid="search-result">
            <span class="main">
              <a class="title" :href="result.url" target="_blank" rel="noopener noreferrer">{{ result.title }}</a>
              <span class="tp-muted meta">{{ result.url }}</span>
              <span class="preview">{{ result.snippet }}</span>
            </span>
            <NButton size="small" :secondary="!!result.saved_source_id" :disabled="busy" @click="saveResult(result)">
              {{ result.saved_source_id ? '查看资料' : '保存为资料' }}
            </NButton>
          </li>
        </ul>
      </NTabPane>
    </NTabs>
  </NCard>

  <NModal
    :show="dialog === 'link'"
    preset="card"
    title="保存网页"
    style="width: min(560px, 94vw)"
    @update:show="(show: boolean) => !show && (dialog = null)"
  >
    <NInput v-model:value="linkUrl" placeholder="https://…" :input-props="{ 'aria-label': '网页链接' }" @keyup.enter="saveLink" />
    <p class="tp-muted hint">只能读取公网上的网页。需要登录或由脚本生成的页面可能读不到正文，可以改用笔记粘贴内容。</p>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="dialog = null">取消</NButton>
        <NButton type="primary" :loading="busy" :disabled="!linkUrl.trim()" @click="saveLink">保存</NButton>
      </div>
    </template>
  </NModal>

  <NModal
    :show="dialog === 'note'"
    preset="card"
    title="写笔记"
    style="width: min(640px, 94vw)"
    @update:show="(show: boolean) => !show && (dialog = null)"
  >
    <NInput v-model:value="noteTitle" maxlength="300" placeholder="标题" :input-props="{ 'aria-label': '笔记标题' }" class="note-title" />
    <NInput v-model:value="noteText" type="textarea" :autosize="{ minRows: 6, maxRows: 16 }" placeholder="内容，例如采访记录、产品参数" :input-props="{ 'aria-label': '笔记内容' }" />
    <template #footer>
      <div class="footer">
        <NButton secondary @click="dialog = null">取消</NButton>
        <NButton type="primary" :loading="busy" :disabled="!noteTitle.trim() || !noteText.trim()" @click="saveNote">保存</NButton>
      </div>
    </template>
  </NModal>

  <SourceDrawer :workspace-id="workspaceId" :source-id="openId" :can-edit="canEdit" @close="openId = null" />
</template>

<style scoped>
.filters {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.search {
  flex: 1;
}

.kind {
  width: 140px;
}

.alert {
  margin-bottom: 12px;
}

.list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.row {
  display: flex;
  width: 100%;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 8px;
  border: 0;
  border-bottom: 1px solid var(--tp-border);
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.row:hover {
  background: var(--tp-secondary-soft);
}

.row.static {
  cursor: default;
}

.row.static:hover {
  background: none;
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

.preview {
  overflow: hidden;
  color: var(--tp-text-muted);
  font-size: 13px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.tags {
  display: flex;
  gap: 6px;
}

.hint {
  margin: 8px 0 0;
  font-size: 12px;
}

.note-title {
  margin-bottom: 8px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
