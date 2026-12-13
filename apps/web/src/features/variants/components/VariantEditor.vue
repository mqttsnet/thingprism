<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconCircleX,
  IconCrop,
  IconDeviceFloppy,
  IconDownload,
  IconHistory,
  IconPhoto,
  IconSend,
  IconSparkles,
  IconTrash,
  IconVideo,
  IconX,
} from '@tabler/icons-vue'
import {
  NAlert,
  NButton,
  NCard,
  NDropdown,
  NForm,
  NFormItem,
  NInput,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSpin,
  useDialog,
  useMessage,
} from 'naive-ui'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import AssistantPanel from '@/features/ai/components/AssistantPanel.vue'
import type { Draft, Fields, Snapshot } from '@/features/editor/api'
import ConflictDialog from '@/features/editor/components/ConflictDialog.vue'
import HistoryDrawer from '@/features/editor/components/HistoryDrawer.vue'
import { useDraftSync, type SyncStatus } from '@/features/editor/composables/useDraftSync'
import { exportUrl, restoreRevision, type RevisionOut } from '@/features/library/api'
import { assetUrl, type Asset } from '@/features/media/api'
import AssetPicker from '@/features/media/components/AssetPicker.vue'
import { useUploader } from '@/features/media/useUploader'
import PublishDialog from '@/features/publishing/components/PublishDialog.vue'
import { ApiError } from '@/shared/api/client'
import { download } from '@/shared/lib/download'
import { formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'
import { copyText } from '@/shared/lib/clipboard'

import { platformById, usePlatforms } from '../api'
import { DELETE_CONFIRM, useDeleteVariant } from '../composables/useDeleteVariant'
import { useVariantBridge } from '../composables/useVariantBridge'
import { charCount, cleanTags, composeBody, pictures, postText, type Picture } from '../post'
import CoverCropper from './CoverCropper.vue'
import DocumentTabs from './DocumentTabs.vue'
import ImageStrip from './ImageStrip.vue'
import PhonePreview from './PhonePreview.vue'
import UpstreamDialog from './UpstreamDialog.vue'

/**
 * One platform version: the post's fields on the left, the phone preview and the platform's checks
 * on the right. Saving, history, conflicts and the assistant work as in the master editor.
 */
const props = defineProps<{
  workspaceId: string
  workspaceName: string
  workId: string
  workTitle: string
  documentId: string
  canEdit: boolean
}>()

const message = useMessage()
const dialog = useDialog()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const platforms = usePlatforms(() => props.workspaceId)
const { upload, uploading } = useUploader(() => props.workspaceId)
const urlOf = (assetId: string) => assetUrl(props.workspaceId, assetId)

const form = reactive({ title: '', text: '', images: [] as Picture[], cover: null as string | null, fields: {} as Fields })
const ready = ref(false)
const loadError = ref('')
let applying = false

function read(): Snapshot {
  return {
    title: form.title,
    body: composeBody(form.text, form.images),
    cover: form.cover,
    fields: JSON.parse(JSON.stringify(form.fields)) as Fields,
  }
}

function apply(snapshot: Snapshot) {
  applying = true
  form.title = snapshot.title
  form.text = postText(snapshot.body)
  form.images = pictures(snapshot.body)
  form.cover = snapshot.cover
  form.fields = { ...(snapshot.fields ?? {}) }
  applying = false
}

const sync = useDraftSync({
  workspaceId: props.workspaceId,
  documentId: props.documentId,
  read,
  apply,
  onRemote: () => message.info('已载入在其他窗口保存的最新内容'),
})
watch(
  form,
  () => {
    if (!applying && ready.value && props.canEdit) sync.touch()
  },
  { deep: true, flush: 'sync' },
)

const latest = computed(() => sync.latest.value)
const platform = computed(() => platformById(platforms.data.value, latest.value?.platform))
const format = computed(() => platform.value?.formats.find((f) => f.kind === form.fields.format) ?? platform.value?.formats[0])
const tags = computed({
  get: () => (form.fields.tags as string[] | undefined) ?? [],
  set: (value: string[]) => (form.fields = { ...form.fields, tags: cleanTags(value) }),
})
/** The menu offers what was typed without the # the platform adds itself. */
function tagOption(label: string) {
  const tag = cleanTags([label])[0] ?? label
  return { label: tag, value: tag }
}
/** Match options as cleaned too, so 「#手作」 still offers 「手作」 to pick with Enter. */
function tagFilter(pattern: string, option: { label?: unknown }) {
  const typed = cleanTags([pattern])[0] ?? pattern
  return String(option.label ?? '').includes(typed)
}
const issues = computed(() => latest.value?.issues ?? [])
const errors = computed(() => issues.value.filter((i) => i.level === 'error'))
const upstream = computed(() => latest.value?.upstream ?? null)
const titleLength = computed(() => charCount(form.title.trim()))
const textLength = computed(
  () => charCount(form.text.trim()) + (platform.value?.title_max === null && form.title.trim() ? titleLength.value + 1 : 0),
)
const videoId = computed(() => (form.fields.video_asset_id as string | null | undefined) ?? null)

function setField(key: string, value: unknown) {
  form.fields = { ...form.fields, [key]: value }
}

onMounted(async () => {
  try {
    apply(await sync.load())
    ready.value = true
  } catch (error) {
    loadError.value = error instanceof ApiError ? error.message : '无法读取平台稿，请检查网络后刷新'
  }
})

// ---------------------------------------------------------------- pictures and cover

const picker = ref<'images' | 'cover' | 'video' | null>(null)
const cropping = ref(false)
const cropSource = computed(() => form.cover ?? form.images[0]?.assetId ?? null)

function onPick(assets: Asset[]) {
  if (!assets.length) return
  if (picker.value === 'cover') form.cover = assets[0]!.id
  else if (picker.value === 'video') setField('video_asset_id', assets[0]!.id)
  else form.images = [...form.images, ...assets.map((a) => ({ assetId: a.id, caption: '' }))]
}

async function onCropped(file: File) {
  const [asset] = await upload([file])
  if (asset) {
    form.cover = asset.id
    message.success('已裁切并设为封面')
  }
}

// ---------------------------------------------------------------- saving, history, export

async function save(): Promise<boolean> {
  const result = await sync.commit('save')
  if (result === 'created') message.success('已保存为新的修订')
  else if (result === 'unchanged') message.info('内容和上一次保存的相同')
  else if (!sync.conflict.value) message.error(sync.errorMessage.value || '暂时连不上服务器，修改已暂存在本机')
  return result !== 'failed'
}

const historyOpen = ref(false)

// ---------------------------------------------------------------- publishing

const { can, has } = useWorkspace()
/** The assistant needs the AI feature; publishing needs 分发与复盘. */
const canPublish = computed(() => can('operator') && has('publishing'))
const canUseAssistant = computed(() => props.canEdit && has('ai'))
const publishing = ref(false)
const preparing = ref(false)

/** What goes out is the saved draft, so unsent edits are sent to the server first. */
async function openPublish() {
  preparing.value = true
  try {
    await sync.flush()
    if (sync.status.value === 'conflict' || sync.status.value === 'offline' || sync.status.value === 'error') {
      message.error('还有修改没保存到服务器，处理后再发布')
      return
    }
    await queryClient.invalidateQueries({ queryKey: ['variants', props.workspaceId] })
    publishing.value = true
  } finally {
    preparing.value = false
  }
}

async function restore(revision: RevisionOut) {
  await sync.flush()
  try {
    const result = await restoreRevision(props.workspaceId, revision.id, sync.version.value)
    if (result.draft) sync.replace(result.draft)
    historyOpen.value = false
    message.success(result.created ? `已恢复修订 #${revision.number}` : '内容和当前修订相同')
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '恢复失败，请稍后再试')
    void sync.refresh()
  }
}

function postCopy(): string {
  const parts = [form.title.trim(), form.text.trim()]
  if (tags.value.length) parts.push(tags.value.map((t) => `#${t}`).join(' '))
  if (form.fields.price) parts.push(`售价：¥${String(form.fields.price)}`)
  return parts.filter(Boolean).join('\n\n')
}

const exportOptions = [
  { key: 'copy', label: '复制文案' },
  { key: 'text', label: '下载文案（.txt）' },
  { key: 'package', label: '下载发布包（文案和按顺序编号的图片）' },
]

async function exportAs(key: string) {
  if (key === 'copy') {
    if (await copyText(postCopy())) message.success('文案已复制，可以直接粘贴到平台')
    else message.error('复制失败，可以改用「下载文案」')
    return
  }
  if (!(await sync.commit('save').then((r) => r !== 'failed')) || !sync.headRevisionId.value) {
    message.error('先要保存成功才能导出')
    return
  }
  download(exportUrl(props.workspaceId, sync.headRevisionId.value, key as 'text' | 'package'))
}

// ---------------------------------------------------------------- deleting

const { remove } = useDeleteVariant(() => props.workspaceId)
/** Set once the server deleted this version: leaving saves nothing and asks nothing. */
let deleted = false

function confirmDelete() {
  dialog.warning({
    title: `删除这份${platform.value?.name ?? ''}平台稿？`,
    content: DELETE_CONFIRM,
    positiveText: '删除',
    negativeText: '取消',
    positiveButtonProps: { type: 'error' },
    onPositiveClick: async () => {
      await remove(props.workId, props.documentId, async () => {
        deleted = true
        sync.discard()
        await router.replace({ name: 'work', params: { workspaceId: props.workspaceId, workId: props.workId } })
      })
    },
  })
}

// ---------------------------------------------------------------- master updates

const upstreamOpen = ref(false)
const bridge = useVariantBridge(sync, form, props.documentId, () => platform.value?.name ?? null)

async function syncQuick() {
  upstreamOpen.value = true
}

function onSynced(draft: Draft) {
  sync.replace(draft)
  void queryClient.invalidateQueries({ queryKey: ['work', props.workspaceId, props.workId] })
}

// ---------------------------------------------------------------- assistant

const ASSISTANT_KEY = 'thingprism.variant.assistant'
const assistantOpen = ref(canUseAssistant.value && globalThis.localStorage?.getItem(ASSISTANT_KEY) === 'open')
watch(assistantOpen, (open) => globalThis.localStorage?.setItem(ASSISTANT_KEY, open ? 'open' : 'closed'))
const assistant = ref<InstanceType<typeof AssistantPanel>>()

// Opened right after creating with 「让 AI 改写」: ask for the rewrite once the panel is there.
watch(
  [() => route.query.adapt, ready, platform],
  async ([adapt]) => {
    if (!adapt || !ready.value || !platform.value || !props.canEdit) return
    assistantOpen.value = true
    await nextTick()
    await router.replace({ query: {} })
    await assistant.value?.run('adapt')
  },
  { immediate: true },
)

// ---------------------------------------------------------------- leaving

function onKeydown(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
    event.preventDefault()
    void save()
  }
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  void Promise.all([
    queryClient.invalidateQueries({ queryKey: ['work', props.workspaceId, props.workId] }),
    queryClient.invalidateQueries({ queryKey: ['variants', props.workspaceId] }),
  ])
})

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
  if (deleted || loadError.value || sync.status.value === 'loading' || !props.canEdit) return true
  if (sync.conflict.value) return confirmLeave('还有一处冲突没有选择保留哪一边。内容已暂存在本机，下次打开时会再次请你对照。')
  if ((await sync.commit('close')) !== 'failed') return true
  return confirmLeave('修改已暂存在这台设备的浏览器里，下次打开时会继续同步。')
}
onBeforeRouteLeave(beforeLeave)
onBeforeRouteUpdate(beforeLeave)

const STATUS_TEXT: Record<SyncStatus, string> = {
  loading: '正在读取…',
  pending: '有未保存的修改',
  saving: '正在保存…',
  saved: '草稿已保存',
  offline: '连不上服务器，修改已暂存在本机',
  error: '保存失败',
  conflict: '有冲突需要处理',
}
const statusText = computed(() => {
  if (uploading.value) return `正在上传 ${uploading.value} 个文件…`
  if (sync.status.value === 'error') return `保存失败：${sync.errorMessage.value}`
  if (sync.status.value === 'saved' && sync.savedAt.value) return `${STATUS_TEXT.saved} · ${formatTime(sync.savedAt.value)}`
  return STATUS_TEXT[sync.status.value]
})
const pageTitle = computed(() => (platform.value ? `${platform.value.name}平台稿` : '平台稿'))
const optionValue = (key: string) => (form.fields[key] as string | undefined) ?? 'default'
</script>

<template>
  <PageHeader :title="pageTitle" :trail="[workspaceName, '作品', workTitle || '未命名作品', platform?.name ?? '平台稿']">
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
      <NButton v-if="canEdit" secondary aria-label="删除平台稿" title="删除平台稿" data-testid="variant-delete" @click="confirmDelete">
        <template #icon><IconTrash :size="18" stroke="1.7" /></template>
      </NButton>
      <NButton v-if="canEdit" :type="canPublish ? 'default' : 'primary'" :secondary="canPublish" :disabled="!ready" @click="save">
        <template #icon><IconDeviceFloppy :size="18" stroke="1.7" /></template>
        保存
      </NButton>
      <NButton v-if="canPublish" type="primary" :disabled="!ready" :loading="preparing" data-testid="variant-publish" @click="openPublish">
        <template #icon><IconSend :size="18" stroke="1.7" /></template>
        发布
      </NButton>
    </template>
  </PageHeader>
  <PublishDialog v-model:show="publishing" :workspace-id="workspaceId" :variant-ids="[documentId]" @published="router.push({ name: 'publish', params: { workspaceId }, query: { view: 'active' } })" />

  <DocumentTabs :workspace-id="workspaceId" :work-id="workId" :current="documentId" />

  <NAlert v-if="loadError" type="error" :bordered="false">{{ loadError }}</NAlert>
  <template v-else>
    <NAlert v-if="upstream?.behind" type="warning" :bordered="false" class="upstream" data-testid="upstream-notice">
      母稿已更新到修订 #{{ upstream.master_head_number }}（这份平台稿基于 #{{ upstream.derived_from_number ?? '?' }}）。
      {{ upstream.edited ? '你改过这份平台稿，可以先对照再决定。' : '这份平台稿还没改过，可以直接用母稿更新。' }}
      <NButton v-if="canEdit" size="small" type="warning" secondary class="upstream-action" @click="syncQuick">对照更新</NButton>
    </NAlert>

    <div class="layout" :class="{ split: assistantOpen }">
      <NSpin :show="!ready" class="form-col">
        <NCard class="form-card" content-style="padding: 0">
          <div class="toolbar">
            <span v-if="format" class="tp-muted">{{ format.label }} · {{ format.automation_label }}</span>
            <span class="status" role="status" data-testid="save-status">{{ statusText }}</span>
          </div>
          <NForm v-if="platform" class="form" label-placement="top" :disabled="!canEdit">
            <NFormItem v-if="platform.formats.length > 1" label="内容形式">
              <NRadioGroup :value="format?.kind" name="format" @update:value="(v: string) => setField('format', v)">
                <NRadioButton v-for="f in platform.formats" :key="f.kind" :value="f.kind">{{ f.label }}</NRadioButton>
              </NRadioGroup>
            </NFormItem>

            <NFormItem :label="platform.title_max === null ? '标题（发布在描述开头）' : '标题'">
              <div class="counted">
                <NInput v-model:value="form.title" :input-props="{ 'aria-label': '平台稿标题' }" placeholder="标题" maxlength="200" />
                <span
                  v-if="platform.title_max !== null"
                  class="count"
                  :class="{ over: titleLength > platform.title_max }"
                  data-testid="title-count"
                >
                  {{ titleLength }}/{{ platform.title_max }}
                </span>
              </div>
            </NFormItem>

            <NFormItem :label="platform.id === 'xianyu' ? '宝贝描述' : '正文'">
              <div class="counted">
                <NInput
                  v-model:value="form.text"
                  type="textarea"
                  :autosize="{ minRows: 8, maxRows: 24 }"
                  :input-props="{ 'aria-label': '平台稿正文' }"
                  placeholder="正文按行发布，空行会保留"
                />
                <span class="count" :class="{ over: textLength > platform.text_max }" data-testid="text-count">
                  {{ textLength }}/{{ platform.text_max }}
                </span>
              </div>
            </NFormItem>

            <NFormItem v-if="platform.tags_max" :label="`话题（建议不超过 ${platform.tags_max} 个）`">
              <NSelect
                v-model:value="tags"
                multiple
                filterable
                tag
                :show-arrow="false"
                :options="[]"
                :on-create="tagOption"
                :filter="tagFilter"
                :input-props="{ 'aria-label': '话题' }"
                placeholder="输入话题后按回车，不用加 #"
              />
            </NFormItem>

            <NFormItem v-if="format?.video" label="视频">
              <div class="video-row">
                <video v-if="videoId" class="video-thumb" :src="urlOf(videoId)" muted controls preload="metadata" />
                <NButton secondary @click="picker = 'video'">
                  <template #icon><IconVideo :size="16" /></template>
                  {{ videoId ? '更换视频' : '选择视频' }}
                </NButton>
                <NButton v-if="videoId" quaternary @click="setField('video_asset_id', null)">移除</NButton>
              </div>
            </NFormItem>

            <NFormItem v-else :label="`图片（${form.images.length}/${format?.images_max ?? 0}，按顺序发布）`">
              <ImageStrip v-model:images="form.images" :url-of="urlOf" :max="format?.images_max ?? 99" :disabled="!canEdit" @add="picker = 'images'" />
            </NFormItem>

            <NFormItem :label="`封面（建议 ${platform.cover_ratios.join(' 或 ')}）`">
              <div class="cover-row">
                <img v-if="form.cover" class="cover" :src="urlOf(form.cover)" alt="封面" />
                <span v-else class="tp-muted hint">{{ format?.video ? '不设置时平台会截取视频画面' : '不设置时用第一张图片' }}</span>
                <NButton size="small" secondary @click="picker = 'cover'">
                  <template #icon><IconPhoto :size="16" /></template>
                  {{ form.cover ? '更换' : '选择封面' }}
                </NButton>
                <NButton size="small" secondary :disabled="!cropSource" @click="cropping = true">
                  <template #icon><IconCrop :size="16" /></template>
                  裁切
                </NButton>
                <NButton v-if="form.cover" size="small" quaternary @click="form.cover = null">
                  <template #icon><IconX :size="16" /></template>
                  移除
                </NButton>
              </div>
            </NFormItem>

            <NFormItem v-if="platform.price" label="售价">
              <NInput
                :value="(form.fields.price as string | undefined) ?? ''"
                :input-props="{ 'aria-label': '售价', inputmode: 'decimal' }"
                placeholder="例如 88 或 88.50；也可以发布时再填"
                @update:value="(v: string) => setField('price', v.replace(/[^\d.]/g, ''))"
              >
                <template #prefix>¥</template>
              </NInput>
            </NFormItem>

            <div v-if="platform.options.length" class="options">
              <NFormItem v-for="option in platform.options" :key="option.key" :label="option.label">
                <NSelect
                  filterable
                  :value="optionValue(option.key)"
                  :options="option.choices"
                  :aria-label="option.label"
                  @update:value="(v: string) => setField(option.key, v)"
                />
              </NFormItem>
            </div>
          </NForm>
        </NCard>
      </NSpin>

      <aside class="side">
        <NCard size="small" title="发布前检查" class="checks" data-testid="variant-checks">
          <p v-if="latest?.ai_generated" class="ai" data-testid="variant-ai-label">
            <IconSparkles :size="16" /> 含 AI 生成内容：这篇作品采纳过 AI 建议，发布时要声明
          </p>
          <ul v-if="issues.length" class="issues">
            <li v-for="issue in issues" :key="issue.code" :class="issue.level" data-testid="variant-issue" :data-code="issue.code">
              <IconCircleX v-if="issue.level === 'error'" :size="16" />
              <IconAlertTriangle v-else :size="16" />
              {{ issue.message }}
            </li>
          </ul>
          <p v-else class="ok"><IconCircleCheck :size="16" /> 符合{{ platform?.name }}的规则，可以发布</p>
          <p v-if="errors.length" class="tp-muted small">有问题的平台稿可以继续编辑和导出，但不能加入发布队列。</p>
          <p v-if="issues.some((i) => i.confirm)" class="tp-muted small">
            合规提醒不挡发布，但加入发布队列前要你逐条确认。
          </p>
          <details v-if="platform?.tips.length" class="tips">
            <summary>{{ platform.name }}写作提示</summary>
            <ul>
              <li v-for="tip in platform.tips" :key="tip">{{ tip }}</li>
            </ul>
          </details>
        </NCard>
        <PhonePreview
          v-if="platform && format"
          :platform="platform"
          :format="format.kind"
          :title="form.title"
          :text="form.text"
          :tags="tags"
          :images="form.images.map((p) => urlOf(p.assetId))"
          :cover="form.cover ? urlOf(form.cover) : null"
          :video="videoId ? urlOf(videoId) : null"
          :price="(form.fields.price as string | undefined) ?? ''"
          :author="workspaceName"
        />
      </aside>

      <aside v-if="assistantOpen && canUseAssistant && ready" class="assistant-pane" aria-label="AI 助手">
        <NCard class="assistant-card" content-style="padding: 0; height: 100%">
          <AssistantPanel ref="assistant" :workspace-id="workspaceId" :work-id="workId" :bridge="bridge" closable @close="assistantOpen = false" />
        </NCard>
      </aside>
    </div>
  </template>

  <AssetPicker
    :show="picker !== null"
    :workspace-id="workspaceId"
    :single="picker !== 'images'"
    :kind="picker === 'video' ? 'video' : 'image'"
    :title="picker === 'video' ? '选择视频' : picker === 'cover' ? '选择封面图片' : '选择图片'"
    :confirm-label="picker === 'video' ? '使用这个视频' : picker === 'cover' ? '设为封面' : undefined"
    @update:show="(show: boolean) => !show && (picker = null)"
    @pick="onPick"
  />
  <CoverCropper
    v-if="platform"
    v-model:show="cropping"
    :src="cropSource ? urlOf(cropSource) : null"
    :name="form.title.slice(0, 20) || '封面'"
    :ratios="platform.cover_ratios"
    @cropped="onCropped"
  />
  <HistoryDrawer
    v-model:show="historyOpen"
    :workspace-id="workspaceId"
    :document-id="documentId"
    :current-id="sync.headRevisionId.value"
    @restore="restore"
  />
  <UpstreamDialog
    v-model:show="upstreamOpen"
    :workspace-id="workspaceId"
    :document-id="documentId"
    :prepare="bridge.prepare"
    @synced="onSynced"
  />
  <ConflictDialog :conflict="sync.conflict.value" :asset-url="urlOf" :resolve="sync.resolve" />
</template>

<style scoped>
.upstream {
  margin-bottom: 16px;
}

.upstream-action {
  margin-left: 8px;
}

.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 16px;
  align-items: start;
}

.layout.split {
  grid-template-columns: minmax(0, 1fr) 320px 380px;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 20px;
  border-bottom: 1px solid var(--tp-border);
  font-size: 12px;
}

.status {
  margin-left: auto;
  color: var(--tp-text-muted);
}

.form {
  padding: 16px 20px 8px;
}

.counted {
  position: relative;
  width: 100%;
}

.count {
  position: absolute;
  right: 10px;
  bottom: -20px;
  font-size: 12px;
  color: var(--tp-text-muted);
}

.count.over {
  color: var(--tp-error);
  font-weight: 600;
}

.video-row,
.cover-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.video-thumb {
  width: 160px;
  max-height: 200px;
  border-radius: var(--tp-radius);
  background: var(--tp-media);
}

.cover {
  width: 72px;
  height: 96px;
  object-fit: cover;
  border-radius: var(--tp-radius);
  background: var(--tp-media);
}

.hint,
.small {
  font-size: 12px;
}

.options {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 0 12px;
}

.side {
  position: sticky;
  top: var(--tp-sticky-top, 0px);
  display: grid;
  gap: 16px;
}

.issues {
  display: grid;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 13px;
}

.issues li {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}

.issues .error {
  color: var(--tp-error);
}

.issues .warning {
  color: var(--tp-warning);
}

.ai {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin: 0 0 8px;
  padding: 6px 8px;
  border-radius: var(--tp-radius);
  background: var(--tp-info-soft);
  color: var(--tp-info);
  font-size: 13px;
}

.ok {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  color: var(--tp-success);
  font-size: 13px;
}

.tips {
  margin-top: 10px;
  font-size: 12px;
}

.tips summary {
  cursor: pointer;
  color: var(--tp-text-muted);
}

.tips ul {
  margin: 6px 0 0;
  padding-left: 18px;
}

.assistant-pane {
  position: sticky;
  top: 0;
  height: calc(100vh - 64px - 48px);
}

.assistant-card {
  height: 100%;
}

/* Narrower screens: the open assistant takes the preview's column, so the header's 保存 and 发布 stay reachable. */
@media (max-width: 1280px) {
  .layout.split {
    grid-template-columns: minmax(0, 1fr) 380px;
  }

  .layout.split .side {
    display: none;
  }
}

/* Small screens: one column, and the assistant opens over the page. */
@media (max-width: 960px) {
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

  .layout,
  .layout.split {
    grid-template-columns: 1fr;
  }

  .side {
    position: static;
  }
}
</style>
