<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { Schemas } from '@/shared/api/client'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useProxyApi } from '../api'
import { countPasteLines } from '../state'
import SourceField from './SourceField.vue'

/** 批量粘贴: one address on each line. Lines that did not work stay, with the reason. */
const open = defineModel<boolean>('open', { required: true })
const api = useProxyApi()

const text = ref('')
const source = ref('')
const failed = ref<Schemas['ProxyImportFailure'][]>([])
const busy = ref(false)
const count = computed(() => countPasteLines(text.value))
watch(open, (is) => {
  if (!is) return
  text.value = source.value = ''
  failed.value = []
})

async function pasteClipboard() {
  try {
    const clip = await navigator.clipboard.readText()
    if (clip) text.value = text.value.trim() ? `${text.value.trimEnd()}\n${clip}` : clip
  } catch {
    toastError(t('ui.copyBlocked'))
  }
}

async function run() {
  busy.value = true
  const answer = await attempt(api.importLines({ text: text.value, quality_source: source.value || null }), t('common.failed'))
  busy.value = false
  if (!answer) return
  failed.value = answer.value.failed
  if (answer.value.added.length) toastDone(t('proxies.pasted', { count: answer.value.added.length }))
  if (failed.value.length) text.value = failed.value.map((f) => f.line.text).join('\n')
  else open.value = false
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('proxies.paste')" :description="t('proxies.pasteHint')">
    <TextField v-model="text" :label="t('proxies.paste')" hide-label :placeholder="t('proxies.pasteExample')" :rows="7" mono autofocus autocomplete="off" />
    <div class="paste-meta">
      <span v-if="count" class="tp-sub">{{ t('proxies.pasteCount', { count }) }}</span>
      <span class="tp-spacer" />
      <UiButton kind="link" size="s" icon="copy" @click="pasteClipboard">{{ t('proxies.pasteClipboard') }}</UiButton>
    </div>
    <ul v-if="failed.length" role="alert">
      <li v-for="f in failed" :key="f.line.number" class="tp-sub tp-warn">
        {{ t('accounts.importing.failedLine', { line: f.line.number, reason: reasonText(f.reason) }) }}
      </li>
    </ul>
    <SourceField v-model="source" />
    <template #footer>
      <UiButton kind="primary" wide :disabled="!text.trim()" :loading="busy" @click="run">{{ t('proxies.checkAndAdd') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
ul {
  margin-top: 10px;
}

.paste-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}
</style>
