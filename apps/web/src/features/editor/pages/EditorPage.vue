<script setup lang="ts">
import { NButton, NResult, NSpin } from 'naive-ui'
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useWork } from '@/features/library/api'
import DocumentTabs from '@/features/variants/components/DocumentTabs.vue'

import EditorSession from '../components/EditorSession.vue'

const route = useRoute()
const { workspaceId, workspace, canEdit, has } = useWorkspace()
const workId = computed(() => String(route.params.workId))
const work = useWork(workspaceId, workId)
const documentId = computed(() => work.data.value?.master_document_id)
</script>

<template>
  <NResult v-if="!canEdit" status="403" title="没有编辑权限" description="你在这个工作区里只能查看作品。">
    <template #footer>
      <RouterLink :to="{ name: 'work', params: { workspaceId, workId } }"><NButton>查看作品</NButton></RouterLink>
    </template>
  </NResult>
  <NResult v-else-if="work.error.value" status="404" title="作品不存在" description="可能已被删除，或不属于当前工作区。" />
  <!-- One session per document: switching works starts a fresh editor (and saves the old one). -->
  <EditorSession
    v-else-if="documentId"
    :key="documentId"
    :workspace-id="workspaceId"
    :workspace-name="workspace?.name ?? ''"
    :work-id="workId"
    :document-id="documentId"
    :can-use-assistant="canEdit && has('ai')"
  >
    <template #tabs><DocumentTabs :workspace-id="workspaceId" :work-id="workId" :current="documentId" /></template>
  </EditorSession>
  <NSpin v-else class="loading" />
</template>

<style scoped>
.loading {
  display: block;
  margin: 120px auto;
}
</style>
