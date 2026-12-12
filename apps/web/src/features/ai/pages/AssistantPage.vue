<script setup lang="ts">
import { NCard, NResult } from 'naive-ui'
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import PageHeader from '@/shared/ui/PageHeader.vue'

import AssistantPanel from '../components/AssistantPanel.vue'

const { workspaceId, workspace, canEdit } = useWorkspace()
const route = useRoute()
const router = useRouter()
const panel = ref<InstanceType<typeof AssistantPanel>>()

// 新建 AI 对话 (the 新建 menu, ⌘K) opens this page with ?new.
watch(
  [() => route.query.new, panel],
  ([fresh, ready]) => {
    if (!fresh || !ready) return
    ready.newConversation()
    void router.replace({ query: { ...route.query, new: undefined } })
  },
  { immediate: true },
)
</script>

<template>
  <PageHeader title="AI 助手" :trail="[workspace?.name ?? '', '内容']" />
  <NResult v-if="!canEdit" status="403" title="没有使用权限" description="编辑及以上角色可以使用 AI 助手。" />
  <NCard v-else class="panel" content-style="padding: 0; height: 100%">
    <AssistantPanel ref="panel" :workspace-id="workspaceId" :work-id="null" />
  </NCard>
</template>

<style scoped>
.panel {
  max-width: 880px;
  height: calc(100vh - 64px - 140px);
  min-height: 420px;
  margin: 0 auto;
}

/* Phones: the conversation fills the space between the title and the tab bar. */
@media (max-width: 760px) {
  .panel {
    height: calc(100dvh - var(--tp-sticky-top, 0px) - var(--tp-sticky-bottom, 0px) - 100px);
    min-height: 360px;
  }
}
</style>
