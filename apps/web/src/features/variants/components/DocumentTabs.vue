<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconPlus, IconSparkles } from '@tabler/icons-vue'
import { NButton, NTag, useDialog, useMessage } from 'naive-ui'
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { clearAiLabel, useWork } from '@/features/library/api'
import { errorText } from '@/shared/api/client'

import { platformById, usePlatforms } from '../api'
import CreateVariantsDialog from './CreateVariantsDialog.vue'
import PlatformBadge from './PlatformBadge.vue'

/** Switch between a work's master and its platform versions while editing. */
const props = defineProps<{ workspaceId: string; workId: string; current: string }>()
const work = useWork(() => props.workspaceId, () => props.workId)
const platforms = usePlatforms(() => props.workspaceId)
const creating = ref(false)

const { isAdmin } = useWorkspace()
const dialog = useDialog()
const message = useMessage()
const queries = useQueryClient()

/** Only an admin can say a work has no AI-generated content after all; it is audited. */
function clearLabel() {
  dialog.warning({
    title: '去掉「含 AI 生成内容」标记？',
    content:
      '只有确认这篇作品里没有 AI 生成的文字或图片时才去掉。去掉后发布不再要求声明，这次操作会记入审计日志；以后再采纳 AI 建议会重新标上。',
    positiveText: '去掉标记',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await clearAiLabel(props.workspaceId, props.workId)
        await queries.invalidateQueries({ queryKey: ['work', props.workspaceId, props.workId] })
        message.success('已去掉标记')
      } catch (error) {
        message.error(errorText(error, '没有去掉标记，请稍后重试'))
      }
    },
  })
}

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
    <span v-if="work.data.value?.ai_generated" class="ai" data-testid="work-ai-label">
      <NTag size="small" type="info" round :bordered="false" title="这篇作品采纳过 AI 建议，发布时要声明">
        <template #icon><IconSparkles :size="12" /></template>
        含 AI 生成内容
      </NTag>
      <NButton v-if="isAdmin" text size="tiny" class="clear" data-testid="work-ai-clear" @click="clearLabel">去掉标记</NButton>
    </span>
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

.ai {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.clear {
  font-size: 12px;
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
