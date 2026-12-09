<script setup lang="ts">
import { NButton, NTag } from 'naive-ui'
import { computed } from 'vue'

import { diffText } from '@/shared/lib/diff'

import type { Suggestion } from '../api'

/** A proposed change: what it does to the text, and the decision buttons. */
const props = defineProps<{ suggestion: Suggestion; busy?: boolean; canApply: boolean }>()
defineEmits<{ accept: []; discard: []; revert: []; copy: [] }>()

const parts = computed(() =>
  props.suggestion.kind === 'replace' ? diffText(props.suggestion.original, props.suggestion.replacement) : [],
)
const STATUS = {
  pending: null,
  accepted: { label: '已采纳', type: 'success' },
  discarded: { label: '已放弃', type: 'default' },
  reverted: { label: '已撤销采纳', type: 'warning' },
} as const
const status = computed(() => STATUS[props.suggestion.status])
</script>

<template>
  <div class="suggestion" :class="suggestion.status" data-testid="suggestion">
    <div class="head">
      <strong>{{ suggestion.kind === 'replace' ? '修改建议' : '待插入的内容' }}</strong>
      <NTag v-if="status" size="small" :type="status.type" :bordered="false">{{ status.label }}</NTag>
    </div>
    <div v-if="suggestion.kind === 'replace'" class="diff" data-testid="suggestion-diff">
      <span v-for="(part, index) in parts" :key="index" :class="part.type">{{ part.text }}</span>
    </div>
    <div v-else class="insert">{{ suggestion.replacement }}</div>
    <div class="actions">
      <template v-if="suggestion.status === 'pending'">
        <NButton size="small" type="primary" :loading="busy" :disabled="!canApply" @click="$emit('accept')">
          {{ suggestion.kind === 'replace' ? '采纳' : '插入正文' }}
        </NButton>
        <NButton size="small" secondary :disabled="busy" @click="$emit('discard')">放弃</NButton>
      </template>
      <NButton v-else-if="suggestion.status === 'accepted'" size="small" secondary :loading="busy" :disabled="!canApply" @click="$emit('revert')">
        撤销采纳
      </NButton>
      <NButton size="small" quaternary @click="$emit('copy')">复制</NButton>
    </div>
  </div>
</template>

<style scoped>
.suggestion {
  margin-top: 8px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

.suggestion.discarded,
.suggestion.reverted {
  opacity: 0.7;
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 13px;
}

.diff,
.insert {
  max-height: 280px;
  overflow: auto;
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.diff .remove {
  color: var(--tp-error);
  text-decoration: line-through;
  background: color-mix(in srgb, var(--tp-error) 10%, transparent);
}

.diff .add {
  color: var(--tp-success);
  background: color-mix(in srgb, var(--tp-success) 12%, transparent);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
</style>
