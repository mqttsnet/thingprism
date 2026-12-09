<script setup lang="ts">
import { NDrawer, NDrawerContent, NSpin } from 'naive-ui'
import { ref, watch } from 'vue'

import { useRevisions, type RevisionOut } from '@/features/library/api'
import RevisionList from '@/features/library/components/RevisionList.vue'
import RevisionPreview from '@/features/library/components/RevisionPreview.vue'

/** The document's revisions beside the editor; one can be previewed, exported or restored. */
const props = defineProps<{
  show: boolean
  workspaceId: string
  documentId: string
  currentId: string | null
}>()
const emit = defineEmits<{ 'update:show': [boolean]; restore: [RevisionOut] }>()

const revisions = useRevisions(
  () => props.workspaceId,
  () => props.documentId,
)
const opened = ref<string | null>(null)

watch(
  () => props.show,
  (show) => {
    if (show) void revisions.refetch()
  },
)

function restore(revision: RevisionOut) {
  opened.value = null
  emit('restore', revision)
}
</script>

<template>
  <NDrawer :show="show" :width="380" placement="right" @update:show="(value: boolean) => emit('update:show', value)">
    <NDrawerContent title="修订历史" closable>
      <NSpin :show="revisions.isFetching.value && !revisions.data.value">
        <RevisionList :revisions="revisions.data.value ?? []" :current-id="currentId" @open="(id) => (opened = id)" />
      </NSpin>
    </NDrawerContent>
  </NDrawer>
  <RevisionPreview
    :workspace-id="workspaceId"
    :revision-id="opened"
    can-restore
    @close="opened = null"
    @restore="restore"
  />
</template>
