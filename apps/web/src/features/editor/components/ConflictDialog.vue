<script setup lang="ts">
import { NAlert, NButton, NModal } from 'naive-ui'
import { computed, ref } from 'vue'

import { ApiError } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'
import DocView from '@/shared/ui/DocView'

import { snapshotOf } from '../api'
import type { DraftConflict } from '../composables/useDraftSync'

/**
 * Shown when the draft was saved elsewhere since this window loaded it. The user compares both
 * sides and picks one; the other is kept in the history either way.
 */
const props = defineProps<{
  conflict: DraftConflict | null
  assetUrl: (assetId: string) => string
  resolve: (choice: 'mine' | 'theirs') => Promise<void>
}>()

const busy = ref<'mine' | 'theirs' | null>(null)
const error = ref('')
const theirs = computed(() => props.conflict?.theirs)
const theirSnapshot = computed(() => (theirs.value ? snapshotOf(theirs.value) : null))
const who = computed(() => theirs.value?.updated_by_name ?? '另一个窗口')

async function choose(choice: 'mine' | 'theirs') {
  busy.value = choice
  error.value = ''
  try {
    await props.resolve(choice)
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '网络连接中断，请稍后再试'
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <NModal
    :show="!!conflict"
    preset="card"
    title="这篇文稿在别处被修改过"
    :closable="false"
    :mask-closable="false"
    :close-on-esc="false"
    style="width: min(1100px, 96vw)"
    data-testid="conflict-dialog"
  >
    <p class="intro">
      {{ who }}在 {{ theirs ? formatDateTime(theirs.updated_at) : '' }} 保存了这篇文稿，和这个窗口里的内容不一样。请对照后选择保留哪一边。
      没选的那一边会存为一条「冲突时保留」的修订，可以随时在历史里找回。
    </p>
    <NAlert v-if="error" type="error" :show-icon="false" class="error">{{ error }}</NAlert>
    <div v-if="conflict" class="sides">
      <section class="side">
        <h3>这个窗口的内容</h3>
        <div class="doc">
          <DocView :doc="conflict.mine.body" :title="conflict.mine.title || '未命名作品'" :asset-url="assetUrl" />
        </div>
      </section>
      <section v-if="theirSnapshot" class="side">
        <h3>已保存的内容（{{ who }}）</h3>
        <div class="doc">
          <DocView :doc="theirSnapshot.body" :title="theirSnapshot.title || '未命名作品'" :asset-url="assetUrl" />
        </div>
      </section>
    </div>
    <template #footer>
      <div class="actions">
        <NButton :loading="busy === 'theirs'" :disabled="!!busy" @click="choose('theirs')">使用已保存的内容</NButton>
        <NButton type="primary" :loading="busy === 'mine'" :disabled="!!busy" @click="choose('mine')">
          保留这个窗口的内容
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.intro {
  margin: 0 0 16px;
  line-height: 1.7;
  color: var(--tp-text-muted);
}

.error {
  margin-bottom: 16px;
}

.sides {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.side h3 {
  margin: 0 0 8px;
  font-size: 14px;
  color: var(--tp-text-muted);
}

.doc {
  max-height: 56vh;
  overflow: auto;
  padding: 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}

@media (max-width: 760px) {
  .sides {
    grid-template-columns: 1fr;
  }
}
</style>
