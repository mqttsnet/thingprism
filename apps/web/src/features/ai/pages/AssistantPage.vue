<script setup lang="ts">
import { NCard, NResult } from 'naive-ui'

import { useWorkspace } from '@/app/useWorkspace'
import PageHeader from '@/shared/ui/PageHeader.vue'

import AssistantPanel from '../components/AssistantPanel.vue'

const { workspaceId, workspace, canEdit } = useWorkspace()
</script>

<template>
  <PageHeader title="AI 助手" :trail="[workspace?.name ?? '', '内容']" />
  <NResult v-if="!canEdit" status="403" title="没有使用权限" description="编辑及以上角色可以使用 AI 助手。" />
  <NCard v-else class="panel" content-style="padding: 0; height: 100%">
    <AssistantPanel :workspace-id="workspaceId" :work-id="null" />
  </NCard>
</template>

<style scoped>
.panel {
  max-width: 880px;
  height: calc(100vh - 64px - 140px);
  min-height: 420px;
  margin: 0 auto;
}
</style>
