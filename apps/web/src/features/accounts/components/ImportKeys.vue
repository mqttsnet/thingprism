<script setup lang="ts">
import { ref } from 'vue'

import type { Schemas } from '@/shared/api/client'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi } from '../api'

/** Many API keys, one on each line. Lines that did not work stay on the page with the reason. */
const emit = defineEmits<{ done: [] }>()
const api = useAccountApi()

const text = ref('')
const skipped = ref<Schemas['ImportSkipped'][]>([])
const busy = ref(false)

async function run() {
  busy.value = true
  const answer = await attempt(api.importKeys(text.value), t('common.failed'))
  busy.value = false
  if (!answer) return
  const { created } = answer.value
  skipped.value = answer.value.skipped
  if (created.length) toastDone(t('accounts.importing.added', { count: created.length }))
  if (!skipped.value.length) return emit('done')
  const lines = text.value.split('\n')
  text.value = skipped.value.map((s) => lines[s.line - 1] ?? '').join('\n')
}
</script>

<template>
  <form @submit.prevent="run">
    <TextField
      v-model="text"
      :label="t('accounts.importing.keys')"
      :placeholder="t('accounts.importing.keysPlaceholder')"
      :hint="t('accounts.importing.keysHint')"
      :rows="7"
      mono
      autofocus
      autocomplete="off"
    />
    <ul v-if="skipped.length" role="alert">
      <li v-for="s in skipped" :key="s.line" class="tp-sub tp-warn">
        {{ t('accounts.importing.failedLine', { line: s.line, reason: reasonText(s.reason) }) }}
      </li>
    </ul>
    <UiButton kind="primary" type="submit" wide :disabled="!text.trim()" :loading="busy" class="run">{{ t('accounts.importing.run') }}</UiButton>
  </form>
</template>

<style scoped>
ul {
  margin-top: 10px;
}

.run {
  margin-top: 16px;
}
</style>
