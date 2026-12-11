<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconCheck, IconSparkles } from '@tabler/icons-vue'
import { NButton, NCheckbox, NModal, NSpin, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useAIStatus } from '@/features/ai/api'
import { ApiError } from '@/shared/api/client'

import { createVariants, usePlatforms, type Platform } from '../api'
import PlatformBadge from './PlatformBadge.vue'

/**
 * Make platform versions of a work. Each platform shows upfront what it accepts and how it will be
 * published, so the choice is informed. Optionally the AI proposes a rewrite for the first new
 * version; it stays a suggestion until accepted.
 */
const props = defineProps<{ show: boolean; workspaceId: string; workId: string; existing: string[] }>()
const emit = defineEmits<{ 'update:show': [boolean] }>()
const router = useRouter()
const message = useMessage()
const queryClient = useQueryClient()
const platforms = usePlatforms(() => props.workspaceId)
const { has } = useWorkspace()
const hasAI = computed(() => has('ai'))
const ai = useAIStatus(() => props.workspaceId, hasAI)

const chosen = ref<string[]>([])
const adapt = ref(false)
const creating = ref(false)

watch(
  () => props.show,
  (show) => {
    if (!show) return
    chosen.value = []
    adapt.value = !!ai.data.value?.available
  },
)

function toggle(platform: Platform) {
  if (props.existing.includes(platform.id)) return
  chosen.value = chosen.value.includes(platform.id) ? chosen.value.filter((p) => p !== platform.id) : [...chosen.value, platform.id]
}

function limits(platform: Platform): string {
  const parts = [platform.title_max === null ? '无单独标题' : `标题 ≤${platform.title_max}`, `正文 ≤${platform.text_max}`]
  const gallery = platform.formats.find((f) => !f.video)
  if (gallery) parts.push(`图片 ${gallery.images_min}–${gallery.images_max} 张`)
  if (platform.tags_max) parts.push(`话题 ≤${platform.tags_max}`)
  if (platform.price) parts.push('需要售价')
  return parts.join(' · ')
}

const ordered = computed(() => (platforms.data.value ?? []).filter((p) => chosen.value.includes(p.id)).map((p) => p.id))

async function create() {
  if (!ordered.value.length) return
  creating.value = true
  try {
    const work = await createVariants(props.workspaceId, props.workId, ordered.value)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['work', props.workspaceId, props.workId] }),
      queryClient.invalidateQueries({ queryKey: ['variants', props.workspaceId] }),
    ])
    const first = work.documents.find((d) => d.kind === 'variant' && d.platform === ordered.value[0])
    message.success(`已创建 ${ordered.value.length} 份平台稿`)
    emit('update:show', false)
    if (first) {
      await router.push({
        name: 'variant-editor',
        params: { workspaceId: props.workspaceId, workId: props.workId, documentId: first.id },
        query: adapt.value ? { adapt: '1' } : {},
      })
    }
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '创建失败，请稍后重试')
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    title="新建平台稿"
    style="width: min(760px, 96vw)"
    data-testid="create-variants"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <p class="tp-muted intro">
      平台稿从母稿当前的内容生成：图片按顺序排在前面，正文转成纯文本。之后可以单独修改，母稿更新时会提醒你对照，不会自动覆盖。
    </p>
    <NSpin :show="platforms.isPending.value">
      <div class="grid" role="group" aria-label="选择平台">
        <button
          v-for="platform in platforms.data.value ?? []"
          :key="platform.id"
          type="button"
          class="platform"
          :class="{ chosen: chosen.includes(platform.id), done: existing.includes(platform.id) }"
          :aria-pressed="chosen.includes(platform.id)"
          :disabled="existing.includes(platform.id)"
          :data-platform="platform.id"
          @click="toggle(platform)"
        >
          <div class="head">
            <PlatformBadge :short="platform.short" :name="platform.name" />
            <span v-if="existing.includes(platform.id)" class="tp-muted small">已有平台稿</span>
            <IconCheck v-else-if="chosen.includes(platform.id)" :size="18" class="check" />
          </div>
          <p class="desc">{{ platform.description }}</p>
          <ul class="formats">
            <li v-for="format in platform.formats" :key="format.kind">
              <strong>{{ format.label }}</strong>
              <span class="tp-muted">{{ format.automation_label }}</span>
            </li>
          </ul>
          <p class="tp-muted small">{{ limits(platform) }}</p>
        </button>
      </div>
    </NSpin>
    <NCheckbox v-if="hasAI" v-model:checked="adapt" :disabled="!ai.data.value?.available" class="adapt">
      <IconSparkles :size="14" /> 创建后让 AI 按平台规则改写第一份（生成建议，确认后才替换）
    </NCheckbox>
    <p v-if="hasAI && ai.data.value && !ai.data.value.available" class="tp-muted small">AI 暂不可用：{{ ai.data.value.message }}</p>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" :loading="creating" :disabled="!ordered.length" @click="create">
          {{ ordered.length ? `创建 ${ordered.length} 份平台稿` : '选择平台' }}
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 10px;
}

.platform {
  display: grid;
  gap: 6px;
  padding: 12px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: var(--tp-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.platform:hover:not(:disabled) {
  border-color: var(--tp-primary);
}

.platform.chosen {
  border-color: var(--tp-primary);
  background: var(--tp-primary-soft);
}

.platform.done {
  cursor: default;
  opacity: 0.6;
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
}

.check {
  color: var(--tp-primary);
}

.desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
}

.formats {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 12px;
}

.formats li {
  display: flex;
  gap: 8px;
}

.small {
  margin: 0;
  font-size: 12px;
}

.adapt {
  margin-top: 14px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
