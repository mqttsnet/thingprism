<script setup lang="ts">
import { NButton, NModal } from 'naive-ui'

import type { Located } from '../bridge'
import type { Suggestion } from '../api'

/** Shown when the text a suggestion was made for changed while it was being generated. */
defineProps<{ suggestion: Suggestion | null; current: Located | null }>()
const emit = defineEmits<{ close: []; replace: []; copy: [] }>()
</script>

<template>
  <NModal
    :show="!!suggestion"
    preset="card"
    title="原文在生成期间被修改过"
    style="width: min(960px, 94vw)"
    data-testid="compare-dialog"
    @update:show="(show: boolean) => !show && emit('close')"
  >
    <template v-if="suggestion">
      <p class="tp-muted intro">
        {{
          current
            ? '请对照三栏内容，再决定是否用建议替换现在的文字。'
            : '找不到原来选中的文字（可能已被删除或大幅修改）。可以复制建议，自己放到合适的位置。'
        }}
      </p>
      <div class="columns">
        <section>
          <h4>生成时的原文</h4>
          <div class="text">{{ suggestion.original }}</div>
        </section>
        <section>
          <h4>现在的内容</h4>
          <div class="text" data-testid="compare-current">{{ current ? current.text : '（找不到）' }}</div>
        </section>
        <section>
          <h4>AI 建议</h4>
          <div class="text">{{ suggestion.replacement }}</div>
        </section>
      </div>
    </template>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="emit('close')">取消</NButton>
        <NButton secondary @click="emit('copy')">复制建议</NButton>
        <NButton v-if="current" type="primary" @click="emit('replace')">用建议替换现在的内容</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.intro {
  margin: 0 0 12px;
}

.columns {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

h4 {
  margin: 0 0 6px;
  font-size: 13px;
}

.text {
  min-height: 80px;
  max-height: 50vh;
  overflow: auto;
  padding: 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 14px;
  line-height: 1.7;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 720px) {
  .columns {
    grid-template-columns: 1fr;
  }
}
</style>
