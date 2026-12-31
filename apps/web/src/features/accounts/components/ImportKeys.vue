<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePools } from '@/features/pools/api'
import { attempt } from '@/shared/api/attempt'
import type { Schemas } from '@/shared/api/client'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { splitWords } from '@/shared/ui/dialogs'
import SelectField from '@/shared/ui/SelectField.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi } from '../api'

/** Many API keys, one on each line. Optional default tags and gateway pool apply right after import. */
const emit = defineEmits<{ done: [] }>()
const api = useAccountApi()
const pools = usePools()

const text = ref('')
const tagsText = ref('')
const poolId = ref('')
const skipped = ref<Schemas['ImportSkipped'][]>([])
const busy = ref(false)

const gatewayPools = computed(() => (pools.data.value ?? []).filter((p) => p.use === 'gateway'))
const poolOptions = computed(() => [
  { value: '', label: t('signIn.noPool') },
  ...gatewayPools.value.map((p) => ({ value: p.id, label: p.name })),
])

async function run() {
  busy.value = true
  const answer = await attempt(api.importKeys(text.value), t('common.failed'))
  if (!answer) {
    busy.value = false
    return
  }
  const { created } = answer.value
  const ids = created.map((a) => a.id)
  if (ids.length) {
    for (const tag of splitWords(tagsText.value)) {
      await attempt(api.batch({ ids, action: 'add_tag', value: tag }), t('common.failed'))
    }
    if (poolId.value) {
      await attempt(api.batch({ ids, action: 'set_pool', value: poolId.value }), t('common.failed'))
    }
    toastDone(t('accounts.importing.added', { count: created.length }))
  }
  busy.value = false
  skipped.value = answer.value.skipped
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
    <div class="extras">
      <TextField
        v-model="tagsText"
        :label="t('accounts.importing.optionalTag')"
        :placeholder="t('accounts.tagsExample')"
        :hint="t('accounts.importing.optionalTagHint')"
      />
      <SelectField
        v-if="gatewayPools.length"
        v-model="poolId"
        :label="t('accounts.importing.optionalPool')"
        :options="poolOptions"
      />
    </div>
    <ul v-if="skipped.length" role="alert">
      <li v-for="s in skipped" :key="s.line" class="tp-sub tp-warn">
        {{ t('accounts.importing.failedLine', { line: s.line, reason: reasonText(s.reason) }) }}
      </li>
    </ul>
    <UiButton kind="primary" type="submit" wide :disabled="!text.trim()" :loading="busy" class="run">{{ t('accounts.importing.run') }}</UiButton>
  </form>
</template>

<style scoped>
.extras {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 0 12px;
}

ul {
  margin-top: 10px;
}

.run {
  margin-top: 16px;
}
</style>
