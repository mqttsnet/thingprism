<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { NAlert, NButton, NModal, NSpin, useMessage } from 'naive-ui'
import { computed, ref } from 'vue'

import type { Draft } from '@/features/editor/api'
import { ApiError } from '@/shared/api/client'
import { diffText } from '@/shared/lib/diff'

import { getUpstream, syncVariant } from '../api'

/**
 * The master changed after this version was made. Shows what the master changed and what updating
 * would give; nothing changes until the user picks a side.
 */
const props = defineProps<{ show: boolean; workspaceId: string; documentId: string; prepare: () => Promise<number | null> }>()
const emit = defineEmits<{ 'update:show': [boolean]; synced: [Draft] }>()
const message = useMessage()
const working = ref<'update' | 'keep' | null>(null)

const compare = useQuery({
  queryKey: computed(() => ['upstream', props.workspaceId, props.documentId]),
  enabled: computed(() => props.show),
  queryFn: () => getUpstream(props.workspaceId, props.documentId),
  staleTime: 0,
})

const masterDiff = computed(() => {
  const c = compare.data.value
  return c ? diffText(c.master_before?.text ?? '', c.master_now.text) : []
})
const titleChanged = computed(() => {
  const c = compare.data.value
  return !!c && (c.master_before?.title ?? '') !== c.master_now.title
})

async function run(action: 'update' | 'keep') {
  working.value = action
  try {
    const version = await props.prepare()
    if (version === null) {
      message.error('平台稿还没保存成功，请稍后再试')
      return
    }
    const draft = await syncVariant(props.workspaceId, props.documentId, version, action)
    emit('synced', draft)
    emit('update:show', false)
    message.success(action === 'update' ? '已用母稿的新内容更新，更新前的内容存为一条修订' : '已保留现在的平台稿')
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '操作失败，请稍后重试')
  } finally {
    working.value = null
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    title="母稿有更新"
    style="width: min(980px, 96vw)"
    data-testid="upstream-dialog"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <NSpin :show="compare.isPending.value">
      <template v-if="compare.data.value">
        <p class="tp-muted lead">
          这份平台稿基于母稿修订 #{{ compare.data.value.upstream.derived_from_number ?? '?' }}，母稿现在是修订
          #{{ compare.data.value.upstream.master_head_number }}。
          <template v-if="compare.data.value.upstream.edited">平台稿生成后你改过内容。</template>
        </p>
        <div class="columns">
          <section>
            <h4>母稿改了什么</h4>
            <p v-if="titleChanged" class="title-change">
              标题：<del>{{ compare.data.value.master_before?.title || '（空）' }}</del> → <ins>{{ compare.data.value.master_now.title }}</ins>
            </p>
            <div class="diff" data-testid="master-diff">
              <span v-for="(part, index) in masterDiff" :key="index" :class="part.type">{{ part.text }}</span>
            </div>
          </section>
          <section>
            <h4>现在的平台稿</h4>
            <p class="post-title">{{ compare.data.value.current.title || '（无标题）' }}</p>
            <div class="text" data-testid="current-text">{{ compare.data.value.current.text }}</div>
            <p class="tp-muted small">{{ compare.data.value.current.images.length }} 张图片</p>
          </section>
          <section>
            <h4>更新后的平台稿</h4>
            <p class="post-title">{{ compare.data.value.proposed.title || '（无标题）' }}</p>
            <div class="text" data-testid="proposed-text">{{ compare.data.value.proposed.text }}</div>
            <p class="tp-muted small">{{ compare.data.value.proposed.images.length }} 张图片</p>
          </section>
        </div>
        <NAlert type="info" :bordered="false" class="note">
          更新会换成母稿的正文和图片；你在平台稿里改过的标题和封面会保留，话题、售价和发布选项不变。更新前的内容存为一条修订，可以在「历史」里恢复。
        </NAlert>
      </template>
    </NSpin>
    <template #footer>
      <div class="footer">
        <NButton secondary :disabled="!!working" @click="emit('update:show', false)">稍后再说</NButton>
        <NButton secondary :loading="working === 'keep'" :disabled="!compare.data.value || !!working" @click="run('keep')">
          保留现在的平台稿
        </NButton>
        <NButton type="primary" :loading="working === 'update'" :disabled="!compare.data.value || !!working" @click="run('update')">
          用母稿更新
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.lead {
  margin: 0 0 12px;
  font-size: 13px;
}

.columns {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

section {
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

h4 {
  margin: 0 0 8px;
  font-size: 13px;
}

.diff,
.text {
  max-height: 320px;
  overflow: auto;
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.diff .remove,
del {
  color: var(--tp-error);
  text-decoration: line-through;
  background: color-mix(in srgb, var(--tp-error) 10%, transparent);
}

.diff .add,
ins {
  color: var(--tp-success);
  text-decoration: none;
  background: color-mix(in srgb, var(--tp-success) 12%, transparent);
}

.title-change,
.post-title {
  margin: 0 0 6px;
  font-size: 13px;
  font-weight: 600;
}

.small {
  margin: 6px 0 0;
  font-size: 12px;
}

.note {
  margin-top: 12px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 860px) {
  .columns {
    grid-template-columns: 1fr;
  }
}
</style>
