<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconEdit, IconPlus, IconTrash } from '@tabler/icons-vue'
import { NButton, NCard, NEmpty, NPopconfirm, useMessage } from 'naive-ui'
import { computed, ref } from 'vue'

import type { WorkDetail } from '@/features/library/api'
import { assetUrl } from '@/features/media/api'
import { ApiError } from '@/shared/api/client'
import { formatTime } from '@/shared/lib/format'

import { deleteVariant, platformById, usePlatforms } from '../api'
import CreateVariantsDialog from './CreateVariantsDialog.vue'
import PlatformBadge from './PlatformBadge.vue'
import VariantStatus from './VariantStatus.vue'

/** The 平台稿 card on a work's page: every platform version with its state, and the way to add more. */
const props = defineProps<{ workspaceId: string; work: WorkDetail; canEdit: boolean }>()
const message = useMessage()
const queryClient = useQueryClient()
const platforms = usePlatforms(() => props.workspaceId)
const creating = ref(false)

const variants = computed(() => props.work.documents.filter((d) => d.kind === 'variant'))
const existing = computed(() => variants.value.map((d) => d.platform ?? ''))
const formatLabel = (platform: string | null, kind: string | null) =>
  platformById(platforms.data.value, platform)?.formats.find((f) => f.kind === kind)?.label ?? ''

async function remove(documentId: string) {
  try {
    await deleteVariant(props.workspaceId, documentId)
    message.success('已删除平台稿')
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['work', props.workspaceId, props.work.id] }),
      queryClient.invalidateQueries({ queryKey: ['variants', props.workspaceId] }),
    ])
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '删除失败')
  }
}
</script>

<template>
  <NCard title="平台稿" data-testid="work-variants">
    <template #header-extra>
      <NButton v-if="canEdit" size="small" secondary @click="creating = true">
        <template #icon><IconPlus :size="16" /></template>
        新建平台稿
      </NButton>
    </template>
    <NEmpty v-if="!variants.length" description="还没有平台稿">
      <template #extra>
        <p class="tp-muted hint">
          把母稿改写成小红书、抖音、快手、闲鱼的版本：字数、话题和图片按平台规则检查，母稿更新时提醒你对照。
        </p>
        <NButton v-if="canEdit" type="primary" @click="creating = true">新建平台稿</NButton>
      </template>
    </NEmpty>
    <ul v-else class="list">
      <li v-for="doc in variants" :key="doc.id" class="item" data-testid="work-variant" :data-platform="doc.platform">
        <img v-if="doc.cover_asset_id" class="cover" :src="assetUrl(workspaceId, doc.cover_asset_id)" alt="" />
        <div class="main">
          <PlatformBadge
            :short="platformById(platforms.data.value, doc.platform)?.short ?? '?'"
            :name="`${platformById(platforms.data.value, doc.platform)?.name ?? doc.platform} · ${formatLabel(doc.platform, doc.format)}`"
          />
          <strong class="title">{{ doc.title || '（无标题）' }}</strong>
          <span class="meta">
            <VariantStatus :behind="doc.upstream?.behind" :errors="doc.errors" :warnings="doc.warnings" />
            <span class="tp-muted">{{ formatTime(doc.draft_updated_at) }}</span>
          </span>
        </div>
        <div class="actions">
          <RouterLink :to="{ name: 'variant-editor', params: { workspaceId, workId: work.id, documentId: doc.id } }">
            <NButton size="small" secondary>
              <template #icon><IconEdit :size="16" /></template>
              {{ canEdit ? '编辑' : '查看' }}
            </NButton>
          </RouterLink>
          <NPopconfirm v-if="canEdit" @positive-click="remove(doc.id)">
            <template #trigger>
              <NButton size="small" quaternary :aria-label="`删除${platformById(platforms.data.value, doc.platform)?.name ?? ''}平台稿`">
                <template #icon><IconTrash :size="16" /></template>
              </NButton>
            </template>
            删除这份平台稿和它的修订历史？母稿不受影响。
          </NPopconfirm>
        </div>
      </li>
    </ul>
    <CreateVariantsDialog v-model:show="creating" :workspace-id="workspaceId" :work-id="work.id" :existing="existing" />
  </NCard>
</template>

<style scoped>
.hint {
  max-width: 420px;
  margin: 0 auto 12px;
  font-size: 13px;
}

.list {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

.cover {
  flex: none;
  width: 48px;
  height: 64px;
  object-fit: cover;
  border-radius: var(--tp-radius);
  background: var(--tp-media);
}

.main {
  display: grid;
  flex: 1;
  gap: 4px;
  min-width: 0;
  font-size: 13px;
}

.title {
  overflow: hidden;
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.actions {
  display: flex;
  gap: 4px;
}
</style>
