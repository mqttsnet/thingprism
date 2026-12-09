<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { IconDownload, IconRestore } from '@tabler/icons-vue'
import { NButton, NDropdown, NModal, NSpin } from 'naive-ui'
import { computed } from 'vue'

import { assetUrl } from '@/features/media/api'
import { download } from '@/shared/lib/download'
import type { DocNode } from '@/shared/lib/doc'
import { formatDateTime } from '@/shared/lib/format'
import DocView from '@/shared/ui/DocView'

import { EXPORT_FORMATS, exportUrl, getRevision, REASON_LABELS, type ExportFormat, type RevisionOut } from '../api'

/** A saved revision, read-only, with restore and export. */
const props = defineProps<{ workspaceId: string; revisionId: string | null; canRestore: boolean }>()
const emit = defineEmits<{ close: []; restore: [RevisionOut] }>()

const revision = useQuery({
  queryKey: computed(() => ['revision', props.workspaceId, props.revisionId]),
  enabled: computed(() => !!props.revisionId),
  queryFn: () => getRevision(props.workspaceId, props.revisionId!),
  staleTime: Infinity, // revisions never change
})
const data = computed(() => revision.data.value)
const exportOptions = EXPORT_FORMATS.map((f) => ({ key: f.key, label: f.label }))
</script>

<template>
  <NModal
    :show="!!revisionId"
    preset="card"
    :title="data ? `修订 #${data.number}` : '修订'"
    style="width: min(860px, 94vw)"
    @update:show="(show: boolean) => !show && emit('close')"
  >
    <NSpin :show="revision.isPending.value">
      <template v-if="data">
        <p class="tp-muted meta">
          {{ REASON_LABELS[data.reason] }} · {{ formatDateTime(data.created_at) }}
          <template v-if="data.created_by_name"> · {{ data.created_by_name }}</template>
        </p>
        <div class="doc">
          <DocView
            :doc="data.body as unknown as DocNode"
            :title="data.title || '未命名作品'"
            :asset-url="(id: string) => assetUrl(workspaceId, id)"
          />
        </div>
      </template>
    </NSpin>
    <template #footer>
      <div class="actions">
        <NDropdown
          v-if="data"
          :options="exportOptions"
          @select="(format: ExportFormat) => download(exportUrl(workspaceId, data!.id, format))"
        >
          <NButton>
            <template #icon><IconDownload :size="18" stroke="1.7" /></template>
            导出
          </NButton>
        </NDropdown>
        <NButton v-if="canRestore && data" type="primary" @click="emit('restore', data)">
          <template #icon><IconRestore :size="18" stroke="1.7" /></template>
          恢复为当前版本
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.meta {
  margin: 0 0 16px;
  font-size: 13px;
}

.doc {
  max-height: 62vh;
  overflow: auto;
  padding: 4px 8px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
</style>
