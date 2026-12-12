<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconDots, IconSearch, IconUpload } from '@tabler/icons-vue'
import {
  NButton,
  NCard,
  NCheckbox,
  NDropdown,
  NEmpty,
  NInput,
  NModal,
  NRadioButton,
  NRadioGroup,
  NSpin,
  NTag,
  useDialog,
  useMessage,
  type DropdownOption,
} from 'naive-ui'
import { computed, h, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'
import { download } from '@/shared/lib/download'
import { formatBytes, formatDateTime } from '@/shared/lib/format'
import { takeHandOff } from '@/shared/lib/handoff'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { ACCEPT, deleteAsset, updateAsset, useAssets, type Asset, type AssetKind } from '../api'
import AssetThumb from '../components/AssetThumb.vue'
import { UPLOAD_HANDOFF } from '../commands'
import { useUploader } from '../useUploader'

const { workspaceId, workspace, canEdit } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()

const route = useRoute()
const router = useRouter()
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const kind = ref<AssetKind | 'all'>('all')
const archived = ref(false)
const filter = computed(() => ({ q: q.value, kind: kind.value === 'all' ? null : kind.value, archived: archived.value }))
const assets = useAssets(workspaceId, filter)
const items = computed(() => assets.data.value?.items ?? [])

const { upload, uploading } = useUploader(workspaceId)
const fileInput = ref<HTMLInputElement>()
const dragging = ref(false)
const previewing = ref<Asset | null>(null)

async function onFiles(files: FileList | null | undefined) {
  if (!files?.length) return
  const done = await upload(Array.from(files))
  if (done.length) message.success(`已上传 ${done.length} 个素材`)
  if (fileInput.value) fileInput.value.value = ''
}

// Files chosen from the 新建 menu or ⌘K (上传素材) arrive here with ?upload.
watch(
  () => route.query.upload,
  async (flag) => {
    if (!flag) return
    const files = takeHandOff(UPLOAD_HANDOFF)
    await router.replace({ query: { ...route.query, upload: undefined } })
    if (!files.length) return
    const done = await upload(files)
    if (done.length) message.success(`已上传 ${done.length} 个素材`)
  },
  { immediate: true },
)

function onDrop(event: DragEvent) {
  dragging.value = false
  if (canEdit.value) void onFiles(event.dataTransfer?.files)
}

const refresh = () => queryClient.invalidateQueries({ queryKey: ['assets', workspaceId.value] })

function actions(asset: Asset): DropdownOption[] {
  const options: DropdownOption[] = [
    { key: 'preview', label: '预览' },
    { key: 'download', label: '下载' },
  ]
  if (canEdit.value) {
    options.push(
      { key: 'rename', label: '重命名' },
      { key: 'archive', label: asset.archived ? '取消归档' : '归档' },
      { type: 'divider', key: 'd' },
      { key: 'delete', label: '删除', props: { style: 'color: var(--tp-error)' } },
    )
  }
  return options
}

async function onAction(key: string, asset: Asset) {
  if (key === 'preview') previewing.value = asset
  else if (key === 'download') download(`${asset.content_url}&download=true`)
  else if (key === 'rename') rename(asset)
  else if (key === 'archive') {
    await updateAsset(workspaceId.value, asset.id, { archived: !asset.archived })
    message.success(asset.archived ? '已取消归档' : '已归档，作品中仍可正常显示')
    await refresh()
  } else if (key === 'delete') remove(asset)
}

function rename(asset: Asset) {
  const name = ref(asset.name)
  dialog.create({
    title: '重命名素材',
    content: () => h(NInput, { value: name.value, maxlength: 200, 'onUpdate:value': (v: string) => (name.value = v) }),
    positiveText: '保存',
    negativeText: '取消',
    onPositiveClick: async () => {
      if (!name.value.trim()) return false
      await updateAsset(workspaceId.value, asset.id, { name: name.value.trim() })
      await refresh()
    },
  })
}

function remove(asset: Asset) {
  dialog.warning({
    title: '删除素材',
    content: `删除「${asset.name}」后无法恢复。被作品使用的素材不能删除，可以改为归档。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await deleteAsset(workspaceId.value, asset.id)
        message.success('已删除')
      } catch (error) {
        if (error instanceof ApiError && error.code === 'asset_in_use') {
          const { drafts = 0, revisions = 0 } = (error.details ?? {}) as { drafts?: number; revisions?: number }
          message.error(`仍被 ${revisions} 个修订、${drafts} 个草稿使用，不能删除。可以改为归档。`, { duration: 6000 })
        } else {
          throw error
        }
      }
      await refresh()
    },
  })
}
</script>

<template>
  <PageHeader title="素材" :trail="[workspace?.name ?? '', '素材库']">
    <template #actions>
      <NButton v-if="canEdit" type="primary" :loading="uploading > 0" @click="fileInput?.click()">
        <template #icon><IconUpload :size="18" stroke="1.8" /></template>
        上传素材
      </NButton>
      <input
        ref="fileInput"
        type="file"
        :accept="ACCEPT"
        multiple
        hidden
        data-testid="asset-upload-input"
        @change="onFiles(($event.target as HTMLInputElement).files)"
      />
    </template>
  </PageHeader>

  <div class="filters">
    <NInput v-model:value="q" placeholder="搜索素材名称" clearable class="search">
      <template #prefix><IconSearch :size="16" stroke="1.6" /></template>
    </NInput>
    <NRadioGroup v-model:value="kind">
      <NRadioButton value="all">全部</NRadioButton>
      <NRadioButton value="image">图片</NRadioButton>
      <NRadioButton value="video">视频</NRadioButton>
    </NRadioGroup>
    <NCheckbox v-model:checked="archived">只看已归档</NCheckbox>
    <span class="tp-muted count">{{ assets.data.value?.total ?? 0 }} 个</span>
  </div>

  <section
    class="drop-area"
    :class="{ dragging }"
    @dragover.prevent="dragging = canEdit"
    @dragleave.self="dragging = false"
    @drop.prevent="onDrop"
  >
    <NSpin :show="assets.isFetching.value && !items.length">
      <NEmpty v-if="!items.length && !assets.isPending.value" :description="archived ? '没有已归档的素材' : '还没有素材'">
        <template v-if="canEdit && !archived" #extra>
          <span class="tp-muted">把图片或视频拖到这里，或点击右上角「上传素材」</span>
        </template>
      </NEmpty>
      <div class="grid">
        <NCard v-for="asset in items" :key="asset.id" class="asset" size="small" :data-asset-name="asset.name">
          <button class="thumb-button" type="button" :aria-label="`预览 ${asset.name}`" @click="previewing = asset">
            <AssetThumb :asset="asset" />
          </button>
          <div class="asset-meta">
            <div class="asset-name" :title="asset.name">{{ asset.name }}</div>
            <NDropdown trigger="click" :options="actions(asset)" @select="(key: string) => onAction(key, asset)">
              <NButton quaternary circle size="small" :aria-label="`${asset.name} 的操作`">
                <template #icon><IconDots :size="18" /></template>
              </NButton>
            </NDropdown>
          </div>
          <div class="asset-tags">
            <span class="tp-muted">{{ formatBytes(asset.size) }}</span>
            <NTag v-if="asset.reference_count" size="small" :bordered="false" type="info">
              被引用 {{ asset.reference_count }}
            </NTag>
            <NTag v-if="asset.archived" size="small" :bordered="false">已归档</NTag>
          </div>
        </NCard>
      </div>
    </NSpin>
    <div v-if="dragging" class="drop-hint">松开即可上传</div>
  </section>

  <NModal
    :show="!!previewing"
    preset="card"
    :title="previewing?.name"
    style="width: min(920px, 94vw)"
    @update:show="(show: boolean) => !show && (previewing = null)"
  >
    <template v-if="previewing">
      <div class="preview">
        <img v-if="previewing.kind === 'image'" :src="previewing.content_url" :alt="previewing.name" />
        <video v-else :src="previewing.content_url" controls preload="metadata" />
      </div>
      <p class="tp-muted preview-meta">
        {{ previewing.media_type }} · {{ formatBytes(previewing.size) }} · 上传于 {{ formatDateTime(previewing.created_at) }}
        · 被 {{ previewing.reference_count }} 处使用
      </p>
    </template>
  </NModal>
</template>

<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 16px;
  margin-bottom: 20px;
}

.search {
  width: 260px;
}

.count {
  margin-left: auto;
}

.drop-area {
  position: relative;
  min-height: 240px;
  border-radius: var(--tp-radius);
}

.drop-area.dragging {
  outline: 2px dashed var(--tp-primary);
  outline-offset: 6px;
}

.drop-hint {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  font-weight: 600;
  color: var(--tp-primary);
  background: color-mix(in srgb, var(--tp-surface) 80%, transparent);
  pointer-events: none;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 20px;
}

.thumb-button {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  background: none;
  cursor: zoom-in;
}

.asset-meta {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 10px;
}

.asset-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.asset-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  font-size: 13px;
}

.preview {
  display: grid;
  place-items: center;
  background: var(--tp-page);
  border-radius: var(--tp-radius);
}

.preview img,
.preview video {
  max-width: 100%;
  max-height: 70vh;
}

.preview-meta {
  margin: 12px 0 0;
  font-size: 13px;
}

@media (max-width: 760px) {
  .search {
    width: 100%;
  }
}
</style>
