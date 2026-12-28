<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { t } from '@/shared/i18n/text'

import { fetchLastWords } from '../lastWords'

/** Why a window did not open, in the program's own words. */
const props = defineProps<{ workspaceId: string; windowId: string }>()
const text = ref<string | null>(null)
const asked = ref(false)
onMounted(async () => {
  text.value = await fetchLastWords(props.workspaceId, props.windowId).catch(() => null)
  asked.value = true
})
</script>

<template>
  <div class="words" data-testid="last-words" role="group" :aria-label="t('terminal.lastWords')">
    <pre v-if="text" tabindex="0">{{ text }}</pre>
    <p v-else-if="asked" class="tp-sub">{{ t('terminal.saidNothing') }}</p>
  </div>
</template>

<style scoped>
.words {
  overflow: auto;
  max-height: min(56dvh, 560px);
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

pre {
  margin: 0;
  font-family: var(--tp-mono);
  font-size: 12.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
