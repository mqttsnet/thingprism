<script setup lang="ts">
import { ref } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import UiButton from '@/shared/ui/UiButton.vue'

import type { ToolPackage } from '../cliTools'

/** Why a tool was not installed or upgraded, and what its installer wrote about it. */
defineProps<{ failed: ToolPackage }>()
const open = ref(false)
</script>

<template>
  <div>
    <p class="tp-sub tp-warn">
      {{ reasonText(failed.reason) || t('common.failed') }}
      <UiButton v-if="failed.output" kind="link" :aria-expanded="open" @click="open = !open">{{ t('devices.cli.output') }}</UiButton>
    </p>
    <pre v-if="open">{{ failed.output }}</pre>
  </div>
</template>

<style scoped>
p {
  margin: 0;
}

pre {
  margin: 6px 0 0;
  padding: 8px 10px;
  max-height: 160px;
  overflow: auto;
  border: 1px solid var(--tp-border);
  border-radius: 6px;
  font-family: var(--tp-mono);
  font-size: 11.5px;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--tp-text-muted);
}
</style>
