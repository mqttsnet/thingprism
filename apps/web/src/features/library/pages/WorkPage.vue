<script setup lang="ts">
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { IconArchive, IconArchiveOff, IconDownload, IconEdit } from '@tabler/icons-vue'
import { NAlert, NButton, NCard, NDropdown, NEmpty, NResult, NSpin, NTag, useMessage } from 'naive-ui'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { assetUrl } from '@/features/media/api'
import { ApiError } from '@/shared/api/client'
import { download } from '@/shared/lib/download'
import type { DocNode } from '@/shared/lib/doc'
import { formatDateTime } from '@/shared/lib/format'
import DocView from '@/shared/ui/DocView'
import PageHeader from '@/shared/ui/PageHeader.vue'

import {
  EXPORT_FORMATS,
  exportUrl,
  getRevision,
  restoreRevision,
  updateWork,
  useRevisions,
  useWork,
  type ExportFormat,
  type RevisionOut,
} from '../api'
import WorkPublications from '@/features/publishing/components/WorkPublications.vue'
import WorkVariants from '@/features/variants/components/WorkVariants.vue'

import RevisionList from '../components/RevisionList.vue'
import RevisionPreview from '../components/RevisionPreview.vue'

const route = useRoute()
const router = useRouter()
const message = useMessage()
const queryClient = useQueryClient()
const { workspaceId, workspace, canEdit, has } = useWorkspace()
const workId = computed(() => String(route.params.workId))

const work = useWork(workspaceId, workId)
const master = computed(() => work.data.value?.documents.find((d) => d.kind === 'master'))
const head = computed(() => master.value?.head_revision ?? null)
const revisions = useRevisions(workspaceId, () => master.value?.id)
const headContent = useQuery({
  queryKey: computed(() => ['revision', workspaceId.value, head.value?.id]),
  enabled: computed(() => !!head.value),
  queryFn: () => getRevision(workspaceId.value, head.value!.id),
  staleTime: Infinity,
})
const title = computed(() => work.data.value?.title || '未命名作品')
const variantIds = computed(() => (work.data.value?.documents ?? []).filter((d) => d.kind === 'variant').map((d) => d.id))
const opened = ref<string | null>(null)
const exportOptions = EXPORT_FORMATS.map((f) => ({ key: f.key, label: f.label }))

function refresh() {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ['work', workspaceId.value, workId.value] }),
    queryClient.invalidateQueries({ queryKey: ['revisions', workspaceId.value] }),
    queryClient.invalidateQueries({ queryKey: ['works', workspaceId.value] }),
  ])
}

async function toggleArchive() {
  const archived = !work.data.value?.archived
  await updateWork(workspaceId.value, workId.value, { archived })
  message.success(archived ? '已归档' : '已取消归档')
  await refresh()
}

async function restore(revision: RevisionOut) {
  if (!master.value) return
  try {
    const result = await restoreRevision(workspaceId.value, revision.id, master.value.draft_version)
    opened.value = null
    message.success(
      result.created ? `已恢复修订 #${revision.number} 的内容，记为修订 #${result.revision.number}` : '内容与当前修订相同',
    )
    await refresh()
  } catch (error) {
    if (error instanceof ApiError && error.code === 'draft_conflict') {
      message.error('草稿刚被修改过，请刷新后再试')
      await refresh()
    } else throw error
  }
}

function edit() {
  router.push({ name: 'editor', params: { workspaceId: workspaceId.value, workId: workId.value } })
}
</script>

<template>
  <NResult v-if="work.error.value" status="404" title="作品不存在" description="可能已被删除，或不属于当前工作区。" />
  <template v-else>
    <PageHeader :title="title" :trail="[workspace?.name ?? '', '作品', title]">
      <template #actions>
        <NButton v-if="canEdit && work.data.value" secondary @click="toggleArchive">
          <template #icon>
            <IconArchiveOff v-if="work.data.value.archived" :size="18" stroke="1.7" />
            <IconArchive v-else :size="18" stroke="1.7" />
          </template>
          {{ work.data.value.archived ? '取消归档' : '归档' }}
        </NButton>
        <NDropdown
          v-if="head"
          :options="exportOptions"
          @select="(format: ExportFormat) => download(exportUrl(workspaceId, head!.id, format))"
        >
          <NButton secondary>
            <template #icon><IconDownload :size="18" stroke="1.7" /></template>
            导出
          </NButton>
        </NDropdown>
        <NButton v-if="canEdit" type="primary" @click="edit">
          <template #icon><IconEdit :size="18" stroke="1.7" /></template>
          编辑
        </NButton>
      </template>
    </PageHeader>

    <NSpin :show="work.isPending.value">
      <div class="layout">
        <NCard class="content" :title="head ? `修订 #${head.number}` : '内容'">
          <template #header-extra>
            <NTag v-if="work.data.value?.archived" :bordered="false">已归档</NTag>
          </template>
          <NAlert v-if="master && !master.saved && head" type="info" :show-icon="false" class="unsaved">
            草稿在 {{ formatDateTime(master.draft_updated_at) }} 有更新的、还没保存成修订的修改。
          </NAlert>
          <NEmpty v-if="work.isSuccess.value && !head" description="还没有保存过修订。打开编辑器写点什么，再点「保存」。">
            <template v-if="canEdit" #extra><NButton type="primary" @click="edit">打开编辑器</NButton></template>
          </NEmpty>
          <NSpin v-else :show="headContent.isPending.value">
            <DocView
              v-if="headContent.data.value"
              :doc="headContent.data.value.body as unknown as DocNode"
              :title="headContent.data.value.title || '未命名作品'"
              :asset-url="(id: string) => assetUrl(workspaceId, id)"
            />
          </NSpin>
        </NCard>

        <div class="side">
          <WorkVariants v-if="work.data.value" :workspace-id="workspaceId" :work="work.data.value" :can-edit="canEdit" />
          <WorkPublications v-if="work.data.value && has('publishing')" :workspace-id="workspaceId" :work-id="workId" :variant-ids="variantIds" />
          <NCard class="history" title="母稿修订历史">
            <RevisionList :revisions="revisions.data.value ?? []" :current-id="head?.id" @open="(id) => (opened = id)" />
          </NCard>
        </div>
      </div>
    </NSpin>

    <RevisionPreview
      :workspace-id="workspaceId"
      :revision-id="opened"
      :can-restore="canEdit && opened !== head?.id"
      @close="opened = null"
      @restore="restore"
    />
  </template>
</template>

<style scoped>
.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 400px;
  gap: 24px;
  align-items: start;
}

.side {
  display: grid;
  gap: 16px;
}

.unsaved {
  margin-bottom: 16px;
}

@media (max-width: 960px) {
  .layout {
    grid-template-columns: 1fr;
  }
}
</style>
