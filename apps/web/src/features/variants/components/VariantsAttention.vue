<script setup lang="ts">
import { NButton, NEmpty, NSkeleton } from 'naive-ui'

import { useWorkspace } from '@/app/useWorkspace'

import { platformById, usePlatforms, useVariants } from '../api'
import PlatformBadge from './PlatformBadge.vue'
import VariantStatus from './VariantStatus.vue'

/** Home panel: platform versions whose master moved on or that the platform would refuse. */
const { workspaceId } = useWorkspace()
const platforms = usePlatforms(workspaceId)
const variants = useVariants(workspaceId, { attention: true })
</script>

<template>
  <div data-testid="variants-attention">
    <NSkeleton v-if="variants.isPending.value" text :repeat="3" />
    <NEmpty v-else-if="!variants.data.value?.items.length" description="平台稿都没有待处理的问题" size="small" />
    <ul v-else class="list">
      <li v-for="item in variants.data.value.items.slice(0, 5)" :key="item.document_id">
        <RouterLink :to="{ name: 'variant-editor', params: { workspaceId, workId: item.work_id, documentId: item.document_id } }" class="row">
          <PlatformBadge size="small" :short="platformById(platforms.data.value, item.platform)?.short ?? '?'" />
          <span class="title">{{ item.title || item.work_title || '（无标题）' }}</span>
          <VariantStatus :behind="item.behind" :errors="item.errors" :warnings="item.warnings" />
        </RouterLink>
      </li>
    </ul>
    <RouterLink
      v-if="(variants.data.value?.total ?? 0) > 5"
      :to="{ name: 'variants', params: { workspaceId }, query: { attention: '1' } }"
    >
      <NButton size="small" quaternary>查看全部 {{ variants.data.value?.total }} 份</NButton>
    </RouterLink>
  </div>
</template>

<style scoped>
.list {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 4px;
  border-radius: var(--tp-radius);
  color: inherit;
  font-size: 13px;
  text-decoration: none;
}

.row:hover {
  background: var(--tp-page);
}

.title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
