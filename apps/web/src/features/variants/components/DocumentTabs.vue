<script setup lang="ts">
import { IconPlus } from '@tabler/icons-vue'
import { NButton } from 'naive-ui'
import { computed, ref } from 'vue'

import { useWork } from '@/features/library/api'

import { platformById, usePlatforms } from '../api'
import CreateVariantsDialog from './CreateVariantsDialog.vue'
import PlatformBadge from './PlatformBadge.vue'

/** Switch between a work's master and its platform versions while editing. */
const props = defineProps<{ workspaceId: string; workId: string; current: string }>()
const work = useWork(() => props.workspaceId, () => props.workId)
const platforms = usePlatforms(() => props.workspaceId)
const creating = ref(false)

const documents = computed(() => work.data.value?.documents ?? [])
const variants = computed(() => documents.value.filter((d) => d.kind === 'variant'))
const existing = computed(() => variants.value.map((d) => d.platform ?? ''))
</script>

<template>
  <nav class="tabs" aria-label="母稿与平台稿">
    <RouterLink
      v-for="doc in documents"
      :key="doc.id"
      class="tab"
      :class="{ active: doc.id === current }"
      :aria-current="doc.id === current ? 'page' : undefined"
      :to="
        doc.kind === 'master'
          ? { name: 'editor', params: { workspaceId, workId } }
          : { name: 'variant-editor', params: { workspaceId, workId, documentId: doc.id } }
      "
    >
      <template v-if="doc.kind === 'master'">母稿</template>
      <template v-else>
        <PlatformBadge
          size="small"
          :short="platformById(platforms.data.value, doc.platform)?.short ?? '?'"
          :name="platformById(platforms.data.value, doc.platform)?.name ?? doc.platform ?? ''"
        />
        <span v-if="doc.errors" class="dot error" :title="`${doc.errors} 个问题${doc.upstream?.behind ? '，母稿有更新' : ''}`" />
        <span v-else-if="doc.upstream?.behind" class="dot warn" title="母稿有更新" />
      </template>
    </RouterLink>
    <NButton size="small" quaternary @click="creating = true">
      <template #icon><IconPlus :size="16" /></template>
      平台稿
    </NButton>
    <CreateVariantsDialog v-model:show="creating" :workspace-id="workspaceId" :work-id="workId" :existing="existing" />
  </nav>
</template>

<style scoped>
.tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin: -8px 0 16px;
}

.tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border-radius: 99px;
  color: var(--tp-text-muted);
  font-size: 13px;
  text-decoration: none;
}

.tab:hover {
  background: var(--tp-page);
  color: var(--tp-text);
}

.tab.active {
  background: var(--tp-info-soft);
  color: var(--tp-info);
  font-weight: 600;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.dot.warn {
  background: var(--tp-warning);
}

.dot.error {
  background: var(--tp-error);
}
</style>
