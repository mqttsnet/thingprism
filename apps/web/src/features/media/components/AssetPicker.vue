<script setup lang="ts">
import { IconCheck, IconSearch, IconUpload } from '@tabler/icons-vue'
import { NButton, NEmpty, NInput, NModal, NSpin } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { ACCEPT_IMAGES, ACCEPT_VIDEOS, useAssets, type Asset } from '../api'
import { useUploader } from '../useUploader'
import AssetThumb from './AssetThumb.vue'

/**
 * Pick images from the workspace library (or upload new ones), in the order clicked. With
 * ``single`` one image is picked, e.g. a cover. ``kind: 'video'`` picks one video instead.
 */
const props = defineProps<{ show: boolean; workspaceId: string; single?: boolean; kind?: 'image' | 'video'; title?: string; confirmLabel?: string }>()
const emit = defineEmits<{ 'update:show': [boolean]; pick: [Asset[]] }>()

const q = ref('')
const kind = computed(() => props.kind ?? 'image')
const noun = computed(() => (kind.value === 'video' ? '视频' : '图片'))
const filter = computed(() => ({ q: q.value, kind: kind.value }))
const assets = useAssets(() => props.workspaceId, filter)
const selected = ref<Asset[]>([])
const { upload, uploading } = useUploader(() => props.workspaceId)
const fileInput = ref<HTMLInputElement>()

watch(
  () => props.show,
  (show) => {
    if (!show) return
    selected.value = []
    void assets.refetch() // files may have been added elsewhere since the list was loaded
  },
)

function toggle(asset: Asset) {
  if (props.single) {
    selected.value = order(asset) ? [] : [asset]
    return
  }
  const index = selected.value.findIndex((a) => a.id === asset.id)
  if (index >= 0) selected.value.splice(index, 1)
  else selected.value.push(asset)
}

function order(asset: Asset): number {
  return selected.value.findIndex((a) => a.id === asset.id) + 1
}

async function onFiles(files: FileList | null) {
  if (!files?.length) return
  const uploaded = await upload(Array.from(files))
  if (props.single) selected.value = uploaded.slice(0, 1)
  else selected.value.push(...uploaded)
  if (fileInput.value) fileInput.value.value = ''
}

function confirm() {
  emit('pick', [...selected.value])
  emit('update:show', false)
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="title ?? (single ? '选择封面图片' : `从素材库选择${noun}`)"
    style="width: min(860px, 94vw)"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <div class="bar">
      <NInput v-model:value="q" :placeholder="`搜索${noun}`" clearable class="search">
        <template #prefix><IconSearch :size="16" stroke="1.6" /></template>
      </NInput>
      <NButton :loading="uploading > 0" @click="fileInput?.click()">
        <template #icon><IconUpload :size="18" stroke="1.8" /></template>
        上传新{{ noun }}
      </NButton>
      <input ref="fileInput" type="file" :accept="kind === 'video' ? ACCEPT_VIDEOS : ACCEPT_IMAGES" :multiple="!single" hidden @change="onFiles(($event.target as HTMLInputElement).files)" />
    </div>
    <NSpin :show="assets.isFetching.value && !assets.data.value">
      <NEmpty v-if="assets.data.value && !assets.data.value.items.length" :description="`还没有${noun}素材`" />
      <div class="grid">
        <button
          v-for="asset in assets.data.value?.items ?? []"
          :key="asset.id"
          type="button"
          class="pick"
          :class="{ chosen: order(asset) > 0 }"
          :aria-pressed="order(asset) > 0"
          :aria-label="`选择 ${asset.name}`"
          @click="toggle(asset)"
        >
          <AssetThumb :asset="asset" />
          <span class="name">{{ asset.name }}</span>
          <span v-if="order(asset)" class="badge">{{ single ? '✓' : order(asset) }}</span>
        </button>
      </div>
    </NSpin>
    <template #footer>
      <div class="footer">
        <span class="tp-muted">{{ single ? `点选一个${noun}` : '按点选顺序插入' }}</span>
        <NButton type="primary" :disabled="!selected.length" @click="confirm">
          <template #icon><IconCheck :size="18" stroke="1.8" /></template>
          {{ confirmLabel ?? (single ? '设为封面' : (selected.length ? `插入 ${selected.length} 张图片` : '插入图片')) }}
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.bar {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
}

.search {
  flex: 1;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 14px;
  max-height: 56vh;
  overflow: auto;
  padding: 2px;
}

.pick {
  position: relative;
  display: grid;
  gap: 6px;
  padding: 6px;
  border: 2px solid transparent;
  border-radius: calc(var(--tp-radius) + 2px);
  background: none;
  color: inherit;
  text-align: left;
  cursor: pointer;
}

.pick.chosen {
  border-color: var(--tp-primary);
}

.name {
  overflow: hidden;
  font-size: 13px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.badge {
  position: absolute;
  top: 12px;
  right: 12px;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  font-size: 13px;
  font-weight: 700;
  color: #fff;
  background: var(--tp-primary);
}

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
