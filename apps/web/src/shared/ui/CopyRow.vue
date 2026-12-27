<script setup lang="ts">
import { t } from '../i18n/text'
import { copyText } from '../lib/clipboard'
import IconButton from './IconButton.vue'
import { toastDone, toastError } from './toast'

/** Something to copy into another program: an address, a key, a piece of configuration. */
const props = defineProps<{ name: string; value: string; multiline?: boolean }>()

async function copy() {
  if (await copyText(props.value)) toastDone(t('ui.copied', { name: props.name }))
  else toastError(t('ui.copyBlocked'))
}
</script>

<template>
  <div class="copy" :class="{ multiline }">
    <span v-if="!multiline" class="tp-sub name">{{ name }}</span>
    <pre v-if="multiline">{{ value }}</pre>
    <code v-else class="tp-ellipsis" :title="value">{{ value }}</code>
    <slot />
    <IconButton icon="copy" :label="t('ui.copyThis', { name })" @click="copy" />
  </div>
</template>

<style scoped>
.copy {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 46px;
  margin-top: 8px;
  padding: 0 6px 0 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.name {
  flex: none;
  min-width: 38px;
}

code {
  flex: 1;
  min-width: 0;
}

.multiline {
  align-items: flex-start;
  margin-top: 14px;
  padding: 12px 6px 12px 14px;
}

pre {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
