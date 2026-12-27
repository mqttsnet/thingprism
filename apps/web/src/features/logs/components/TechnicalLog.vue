<script setup lang="ts">
import { computed, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTechnicalLog, type TechnicalLine } from '../api'

/** 技术日志: the lines of the programs themselves, for whoever looks for a fault. Redacted when written. */
const words = ref('')
const log = useTechnicalLog(computed(() => words.value.trim()))
const lineText = (l: TechnicalLine) => [l.at?.slice(11, 19), l.level.toUpperCase().padEnd(7), l.process, l.logger, l.text, l.trace_id && `trace=${l.trace_id}`].filter(Boolean).join(' ')
const text = computed(() => (log.data.value?.lines ?? []).map(lineText).join('\n'))

async function copy() {
  if (await copyText(text.value)) toastDone(t('ui.copied', { name: t('logs.tab.technical') }))
  else toastError(t('ui.copyBlocked'))
}
</script>

<template>
  <div class="bar">
    <SearchField v-model="words" :label="t('logs.search')" :placeholder="t('logs.search')" />
    <p class="tp-sub">{{ t('logs.technicalHint') }}</p>
    <UiButton v-if="text" kind="link" @click="copy">{{ t('common.copy') }}</UiButton>
  </div>
  <AsyncState :query="log" :what="t('logs.tab.technical')">
    <EmptyState v-if="!text" icon="file" :title="t('logs.none')" />
    <pre v-else tabindex="0" :aria-label="t('logs.tab.technical')">{{ text }}</pre>
  </AsyncState>
</template>

<style scoped>
.bar {
  display: flex;
  flex: none;
  align-items: center;
  gap: 14px;
  margin: 12px 0 8px;
}

.bar p {
  flex: 1;
}

pre {
  flex: 1;
  overflow: auto;
  min-height: 0;
  padding: 14px 16px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font: 12px/1.7 var(--tp-mono);
  white-space: pre;
}
</style>
