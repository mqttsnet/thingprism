<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconDeviceFloppy, IconDownload, IconHistory, IconPhoto, IconSparkles, IconX } from '@tabler/icons-vue'
import { Placeholder } from '@tiptap/extensions'
import StarterKit from '@tiptap/starter-kit'
import { Editor, EditorContent } from '@tiptap/vue-3'
import { NButton, NCard, NDropdown, NSpin, useDialog, useMessage } from 'naive-ui'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'

import AssistantPanel from '@/features/ai/components/AssistantPanel.vue'
import { EXPORT_FORMATS, exportUrl, restoreRevision, type ExportFormat, type RevisionOut } from '@/features/library/api'
import { ACCEPT_IMAGES, assetUrl, type Asset } from '@/features/media/api'
import AssetPicker from '@/features/media/components/AssetPicker.vue'
import { useUploader } from '@/features/media/useUploader'
import { ApiError } from '@/shared/api/client'
import type { DocNode } from '@/shared/lib/doc'
import { download } from '@/shared/lib/download'
import { formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

import type { Snapshot } from '../api'
import { useAssistantBridge } from '../composables/useAssistantBridge'
import { useDraftSync, type SyncStatus } from '../composables/useDraftSync'
import { Figure, insertFigures } from '../extensions/figure'
import ConflictDialog from './ConflictDialog.vue'
import EditorToolbar from './EditorToolbar.vue'
import HistoryDrawer from './HistoryDrawer.vue'

/** One open document: the editor, its autosave and everything around it. */
const props = defineProps<{
  workspaceId: string
  workspaceName: string
  workId: string
  documentId: string
  /** The member may use the assistant (editors and above). */
  canUseAssistant?: boolean
}>()

const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()
const { upload, uploading } = useUploader(() => props.workspaceId)

const title = ref('')
const cover = ref<string | null>(null)
const editor = shallowRef<Editor>()
const toolbar = ref<InstanceType<typeof EditorToolbar>>()
const titleInput = ref<HTMLTextAreaElement>()
let unmounted = false
const loadError = ref('')
const characters = ref(0)
const picker = ref<'figures' | 'cover' | null>(null)
const historyOpen = ref(false)
const ASSISTANT_KEY = 'thingprism.editor.assistant'
const assistantOpen = ref(props.canUseAssistant && globalThis.localStorage?.getItem(ASSISTANT_KEY) === 'open')
watch(assistantOpen, (open) => globalThis.localStorage?.setItem(ASSISTANT_KEY, open ? 'open' : 'closed'))
const urlOf = (assetId: string) => assetUrl(props.workspaceId, assetId)

const sync = useDraftSync({
  workspaceId: props.workspaceId,
  documentId: props.documentId,
  read: (): Snapshot => ({
    title: title.value,
    body: (editor.value?.getJSON() ?? { type: 'doc' }) as DocNode,
    cover: cover.value,
  }),
  apply: (snapshot) => {
    title.value = snapshot.title
    cover.value = snapshot.cover
    editor.value?.commands.setContent(snapshot.body as never, { emitUpdate: false })
    countCharacters()
  },
  busy: () => editor.value?.view.composing ?? false,
  onRemote: () => message.info('已载入在其他窗口保存的最新内容'),
})

const assistant = useAssistantBridge(editor, sync, props.documentId)

function countCharacters() {
  characters.value = (editor.value?.state.doc.textContent ?? '').replace(/\s/g, '').length
}

function setCover(assetId: string | null) {
  cover.value = assetId
  sync.touch()
}

function imageFiles(files: FileList | null | undefined): File[] {
  const accepted = ACCEPT_IMAGES.split(',')
  const all = Array.from(files ?? [])
  const images = all.filter((file) => accepted.includes(file.type))
  if (images.length < all.length) message.warning('正文里只能插入 PNG、JPEG、GIF 或 WebP 图片，其他文件请到「素材」上传')
  return images
}

/** Upload pasted or dropped images, then insert them where they were put. */
async function uploadAndInsert(files: File[], position?: number) {
  const assets = await upload(files)
  const target = editor.value
  if (!assets.length || !target) return
  const at = position === undefined ? undefined : Math.min(position, target.state.doc.content.size)
  insertFigures(
    target,
    assets.map((a) => a.id),
    at,
  )
}

function onPick(assets: Asset[]) {
  if (!assets.length) return
  if (picker.value === 'cover') setCover(assets[0]!.id)
  else if (editor.value)
    insertFigures(
      editor.value,
      assets.map((a) => a.id),
    )
}

onMounted(async () => {
  let initial: Snapshot
  try {
    initial = await sync.load()
  } catch (error) {
    loadError.value = error instanceof ApiError ? error.message : '无法读取草稿，请检查网络后刷新'
    return
  }
  if (unmounted) return
  title.value = initial.title
  cover.value = initial.cover
  editor.value = new Editor({
    content: initial.body as never,
    extensions: [
      StarterKit.configure({
        heading: { levels: [2, 3] },
        code: false,
        codeBlock: false,
        link: {
          openOnClick: false,
          autolink: true,
          defaultProtocol: 'https',
          isAllowedUri: (url) => /^(https?:\/\/|mailto:)/i.test(url),
        },
      }),
      Placeholder.configure({ placeholder: '从这里开始写正文。图片可以直接粘贴或拖进来。' }),
      Figure.configure({ assetUrl: urlOf, cover: () => cover.value, setCover }),
    ],
    editorProps: {
      attributes: { class: 'tp-doc tp-editor', 'aria-label': '正文', spellcheck: 'false' },
      handlePaste: (_view, event) => {
        const files = event.clipboardData?.files
        // Text copied from a word processor often carries a picture of itself as well; paste the
        // text then. Images copied on their own are uploaded.
        if (!files?.length || event.clipboardData?.getData('text/plain').trim()) return false
        const images = imageFiles(files)
        if (images.length) void uploadAndInsert(images)
        return true
      },
      handleDrop: (view, event, _slice, moved) => {
        const files = event.dataTransfer?.files
        if (moved || !files?.length) return false
        event.preventDefault()
        const images = imageFiles(files)
        const position = view.posAtCoords({ left: event.clientX, top: event.clientY })?.pos
        if (images.length) void uploadAndInsert(images, position)
        return true
      },
    },
    onUpdate: () => {
      countCharacters()
      sync.touch()
    },
  })
  assistant.attach(editor.value)
  countCharacters()
  if (!initial.title && !initial.body.content?.some((n) => n.content?.length)) titleInput.value?.focus()
})

// The title wraps instead of scrolling sideways.
watch(
  [title, titleInput],
  () => {
    const el = titleInput.value
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  },
  { flush: 'post' },
)

onBeforeUnmount(() => {
  unmounted = true
  editor.value?.destroy()
  void Promise.all([
    queryClient.invalidateQueries({ queryKey: ['work', props.workspaceId, props.workId] }),
    queryClient.invalidateQueries({ queryKey: ['works', props.workspaceId] }),
    queryClient.invalidateQueries({ queryKey: ['revisions', props.workspaceId] }),
  ])
})

function onTitleInput(event: Event) {
  const input = event.target as HTMLTextAreaElement
  title.value = input.value.replace(/\n/g, '')
  if (!(event as InputEvent).isComposing) sync.touch()
}

function onTitleKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.isComposing) {
    event.preventDefault()
    editor.value?.commands.focus('start')
  }
}

async function save(): Promise<boolean> {
  const result = await sync.commit('save')
  if (result === 'created') message.success('已保存为新的修订')
  else if (result === 'unchanged') message.info('内容和上一次保存的相同')
  else if (!sync.conflict.value) {
    message.error(sync.errorMessage.value || '暂时连不上服务器，修改已暂存在本机，恢复后会自动同步')
  }
  return result !== 'failed'
}

async function exportAs(format: ExportFormat) {
  if (!(await sync.commit('save').then((r) => r !== 'failed'))) {
    message.error('先要保存成功才能导出')
    return
  }
  if (!sync.headRevisionId.value) {
    message.info('先写点内容再导出')
    return
  }
  download(exportUrl(props.workspaceId, sync.headRevisionId.value, format))
}

async function restore(revision: RevisionOut) {
  await sync.flush()
  try {
    const result = await restoreRevision(props.workspaceId, revision.id, sync.version.value)
    if (result.draft) sync.replace(result.draft)
    historyOpen.value = false
    message.success(
      result.created ? `已恢复修订 #${revision.number}，记为修订 #${result.revision.number}` : '内容和当前修订相同',
    )
  } catch (error) {
    if (error instanceof ApiError && error.code === 'draft_conflict') {
      message.error('草稿刚在别处被修改过，请稍后再试')
      void sync.refresh()
    } else {
      message.error(error instanceof ApiError ? error.message : '网络连接中断，请稍后再试')
    }
  }
}

function onKeydown(event: KeyboardEvent) {
  if (!(event.metaKey || event.ctrlKey) || event.altKey) return
  const key = event.key.toLowerCase()
  if (key === 's') {
    event.preventDefault()
    void save()
  } else if (key === 'k' && editor.value?.isFocused) {
    event.preventDefault()
    toolbar.value?.openLink()
  }
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

// Leaving the editor records a revision ("离开编辑器"). If that fails the edits stay in this
// browser and are offered again next time, so leaving is allowed after a warning.
function confirmLeave(content: string): Promise<boolean> {
  return new Promise((resolve) => {
    dialog.warning({
      title: '修改还没有同步到服务器',
      content,
      positiveText: '仍然离开',
      negativeText: '留在这里',
      onPositiveClick: () => resolve(true),
      onNegativeClick: () => resolve(false),
      onClose: () => resolve(false),
      onMaskClick: () => resolve(false),
    })
  })
}

async function beforeLeave(): Promise<boolean> {
  if (loadError.value || sync.status.value === 'loading') return true
  if (sync.conflict.value) {
    return confirmLeave('还有一处冲突没有选择保留哪一边。这个窗口的内容已暂存在本机，下次打开这篇作品时会再次请你对照。')
  }
  if ((await sync.commit('close')) !== 'failed') return true
  return confirmLeave('修改已暂存在这台设备的浏览器里，下次打开这篇作品时会继续同步。')
}
onBeforeRouteLeave(beforeLeave)
onBeforeRouteUpdate(beforeLeave)

const STATUS_TEXT: Record<SyncStatus, string> = {
  loading: '正在读取…',
  pending: '有未保存的修改',
  saving: '正在保存…',
  saved: '草稿已保存',
  offline: '连不上服务器，修改已暂存在本机，稍后自动同步',
  error: '保存失败',
  conflict: '有冲突需要处理',
}
const statusText = computed(() => {
  const status = sync.status.value
  if (uploading.value) return `正在上传 ${uploading.value} 张图片…`
  if (status === 'error') return `保存失败：${sync.errorMessage.value}`
  if (status === 'saved' && sync.savedAt.value) {
    return `${STATUS_TEXT.saved} · ${formatTime(sync.savedAt.value)}${sync.saved.value ? '' : ' · 未存为修订'}`
  }
  return STATUS_TEXT[status]
})
const statusTone = computed(() =>
  ['offline', 'error', 'conflict'].includes(sync.status.value) ? 'warn' : sync.status.value === 'saved' ? 'ok' : '',
)
const exportOptions = EXPORT_FORMATS.map((f) => ({ key: f.key, label: f.label }))
</script>

<template>
  <PageHeader :title="title || '未命名作品'" :trail="[workspaceName, '作品', '母稿']">
    <template #actions>
      <NButton v-if="canUseAssistant" :type="assistantOpen ? 'info' : 'default'" :aria-pressed="assistantOpen" secondary @click="assistantOpen = !assistantOpen">
        <template #icon><IconSparkles :size="18" stroke="1.7" /></template>
        AI 助手
      </NButton>
      <NButton secondary @click="historyOpen = true">
        <template #icon><IconHistory :size="18" stroke="1.7" /></template>
        历史
      </NButton>
      <NDropdown :options="exportOptions" @select="exportAs">
        <NButton secondary>
          <template #icon><IconDownload :size="18" stroke="1.7" /></template>
          导出
        </NButton>
      </NDropdown>
      <NButton type="primary" :disabled="!editor" @click="save">
        <template #icon><IconDeviceFloppy :size="18" stroke="1.7" /></template>
        保存
      </NButton>
    </template>
  </PageHeader>
  <slot name="tabs" />

  <div class="layout" :class="{ split: assistantOpen }">
    <NCard v-if="loadError" class="paper">
      <p class="tp-muted">{{ loadError }}</p>
    </NCard>
    <NSpin v-else :show="!editor" class="main">
      <NCard class="paper" content-style="padding: 0">
        <div v-if="editor" class="toolbar-wrap">
          <EditorToolbar ref="toolbar" :editor="editor" :uploading="uploading" @image="picker = 'figures'" />
          <span class="status" :class="statusTone" data-testid="save-status" role="status">{{ statusText }}</span>
        </div>
        <div class="sheet">
          <div class="cover-row">
            <template v-if="cover">
              <img class="cover-thumb" :src="urlOf(cover)" alt="封面" />
              <NButton size="small" quaternary @click="picker = 'cover'">更换封面</NButton>
              <NButton size="small" quaternary @click="setCover(null)">
                <template #icon><IconX :size="16" /></template>
                移除封面
              </NButton>
            </template>
            <NButton v-else size="small" quaternary @click="picker = 'cover'">
              <template #icon><IconPhoto :size="16" stroke="1.7" /></template>
              添加封面
            </NButton>
            <span v-if="!cover" class="tp-muted hint">不设置时用正文里的第一张图片</span>
          </div>
          <textarea
            ref="titleInput"
            class="title-input"
            :value="title"
            rows="1"
            maxlength="200"
            placeholder="标题"
            aria-label="标题"
            @input="onTitleInput"
            @compositionend="sync.touch()"
            @keydown="onTitleKeydown"
          />
          <EditorContent v-if="editor" :editor="editor" class="body" />
        </div>
        <footer class="footer tp-muted">{{ characters }} 字</footer>
      </NCard>
    </NSpin>
    <aside v-if="assistantOpen && editor" class="assistant-pane" aria-label="AI 助手">
      <NCard class="assistant-card" content-style="padding: 0; height: 100%">
        <AssistantPanel :workspace-id="workspaceId" :work-id="workId" :bridge="assistant.bridge" closable @close="assistantOpen = false" />
      </NCard>
    </aside>
  </div>

  <AssetPicker
    :show="picker !== null"
    :workspace-id="workspaceId"
    :single="picker === 'cover'"
    @update:show="(show: boolean) => !show && (picker = null)"
    @pick="onPick"
  />
  <HistoryDrawer
    v-model:show="historyOpen"
    :workspace-id="workspaceId"
    :document-id="documentId"
    :current-id="sync.headRevisionId.value"
    @restore="restore"
  />
  <ConflictDialog :conflict="sync.conflict.value" :asset-url="urlOf" :resolve="sync.resolve" />
</template>

<style scoped>
.status {
  margin-left: auto;
  font-size: 12px;
  color: var(--tp-text-muted);
  text-align: right;
}

.status.ok {
  color: var(--tp-success);
}

.status.warn {
  color: var(--tp-warning);
}

.paper {
  max-width: 920px;
  margin: 0 auto;
}

.layout.split {
  display: flex;
  align-items: flex-start;
  gap: 16px;
}

.layout.split .main {
  flex: 1;
  min-width: 0;
}

.assistant-pane {
  position: sticky;
  top: 0;
  flex: none;
  width: 400px;
  height: calc(100vh - 64px - 48px);
}

.assistant-card {
  height: 100%;
}

@media (max-width: 1180px) {
  .assistant-pane {
    position: fixed;
    top: 72px;
    right: 12px;
    bottom: 12px;
    z-index: 20;
    width: min(420px, calc(100vw - 24px));
    height: auto;
    box-shadow: var(--tp-card-shadow);
  }
}

.toolbar-wrap {
  position: sticky;
  top: var(--tp-sticky-top, 0px);
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--tp-border);
  border-radius: var(--tp-radius) var(--tp-radius) 0 0;
  background: var(--tp-surface);
}

.sheet {
  padding: 24px clamp(20px, 6vw, 64px) 32px;
}

.cover-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 34px;
  margin-bottom: 12px;
}

.cover-thumb {
  width: 96px;
  height: 60px;
  object-fit: cover;
  border-radius: var(--tp-radius);
}

.hint {
  font-size: 12px;
}

.title-input {
  display: block;
  width: 100%;
  margin: 0 0 16px;
  padding: 0;
  border: 0;
  background: none;
  font: inherit;
  font-size: 28px;
  font-weight: 700;
  line-height: 1.35;
  color: var(--tp-text);
  resize: none;
  overflow: hidden;
}

.title-input:focus {
  outline: none;
}

.title-input::placeholder {
  color: var(--tp-text-muted);
  opacity: 0.6;
}

.body :deep(.tp-editor) {
  min-height: 50vh;
  outline: none;
}

.body :deep(.tp-editor p.is-editor-empty:first-child::before) {
  content: attr(data-placeholder);
  float: left;
  height: 0;
  color: var(--tp-text-muted);
  opacity: 0.7;
  pointer-events: none;
}

.body :deep(.ProseMirror-selectednode) {
  outline: none;
}

.body :deep(.ProseMirror-gapcursor::after) {
  border-top-color: var(--tp-text);
}

.footer {
  padding: 8px 16px;
  border-top: 1px solid var(--tp-border);
  font-size: 12px;
  text-align: right;
}

/* Phones: one row of tools that scrolls sideways, the save state under it, and the AI assistant as
   a full-screen sheet over the page. */
@media (max-width: 760px) {
  .toolbar-wrap {
    flex-wrap: wrap;
    gap: 2px;
    padding: 6px 8px;
  }

  .toolbar-wrap > :first-child {
    flex: 1 1 100%;
    min-width: 0;
  }

  .status {
    flex: 1 1 100%;
    padding: 0 6px;
    font-size: 11px;
  }

  .sheet {
    padding: 16px 16px 24px;
  }

  .title-input {
    font-size: 24px;
  }

  .assistant-pane {
    top: var(--tp-sticky-top, 0px);
    right: 0;
    bottom: 0;
    left: 0;
    width: auto;
    border-radius: 0;
  }
}
</style>
