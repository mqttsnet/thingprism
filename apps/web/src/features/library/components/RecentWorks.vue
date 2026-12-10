<script setup lang="ts">
import { IconFileText } from '@tabler/icons-vue'
import { NButton, NEmpty, NSkeleton } from 'naive-ui'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { formatTime } from '@/shared/lib/format'

import { createWork, useWorks } from '../api'

/** 工作台 panel: the works changed most recently, opened in the editor (or read-only for viewers). */
const props = defineProps<{ workspaceId: string }>()
const router = useRouter()
const { canEdit } = useWorkspace()
const works = useWorks(() => props.workspaceId, { limit: 6 })
const items = computed(() => works.data.value?.items ?? [])

async function start() {
  const work = await createWork(props.workspaceId)
  await router.push({ name: 'editor', params: { workspaceId: props.workspaceId, workId: work.id } })
}
</script>

<template>
  <NSkeleton v-if="works.isPending.value" text :repeat="4" />
  <NEmpty v-else-if="!items.length" description="还没有作品">
    <template v-if="canEdit" #extra>
      <NButton size="small" type="primary" @click="start">写第一篇</NButton>
    </template>
  </NEmpty>
  <ul v-else class="recent" data-testid="recent-works">
    <li v-for="work in items" :key="work.id">
      <RouterLink :to="{ name: canEdit ? 'editor' : 'work', params: { workspaceId, workId: work.id } }" class="row">
        <IconFileText :size="18" stroke="1.6" class="tp-muted" />
        <span class="title" :class="{ untitled: !work.title }">{{ work.title || '未命名作品' }}</span>
        <span class="tp-muted time">{{ formatTime(work.updated_at) }}</span>
      </RouterLink>
    </li>
    <li class="more">
      <RouterLink :to="{ name: 'works', params: { workspaceId } }">查看全部作品</RouterLink>
    </li>
  </ul>
</template>

<style scoped>
.recent {
  margin: -6px 0 0;
  padding: 0;
  list-style: none;
}

.row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 8px;
  border-radius: 6px;
  color: inherit;
  text-decoration: none;
}

.row:hover {
  background: var(--tp-page);
}

.title {
  flex: 1;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.untitled {
  color: var(--tp-text-muted);
}

.time {
  flex: none;
  font-size: 12px;
}

.more {
  padding: 8px 8px 0;
  font-size: 13px;
}

.more a {
  color: var(--tp-secondary);
}
</style>
