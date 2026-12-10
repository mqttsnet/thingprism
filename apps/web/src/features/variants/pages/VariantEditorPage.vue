<script setup lang="ts">
import { NResult, NSpin } from 'naive-ui'
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useWork } from '@/features/library/api'

import VariantEditor from '../components/VariantEditor.vue'

const route = useRoute()
const { workspaceId, workspace, canEdit } = useWorkspace()
const workId = computed(() => String(route.params.workId))
const documentId = computed(() => String(route.params.documentId))
const work = useWork(workspaceId, workId)
const known = computed(() => work.data.value?.documents.some((d) => d.id === documentId.value && d.kind === 'variant'))
</script>

<template>
  <NResult v-if="work.error.value || (work.data.value && !known)" status="404" title="平台稿不存在" description="可能已被删除，或不属于当前工作区。" />
  <!-- One editor per document: switching versions starts a fresh one (and saves the old one). -->
  <VariantEditor
    v-else-if="work.data.value"
    :key="documentId"
    :workspace-id="workspaceId"
    :workspace-name="workspace?.name ?? ''"
    :work-id="workId"
    :work-title="work.data.value.title"
    :document-id="documentId"
    :can-edit="canEdit"
  />
  <NSpin v-else class="loading" />
</template>

<style scoped>
.loading {
  display: block;
  margin: 120px auto;
}
</style>
