<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import SelectField from '@/shared/ui/SelectField.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTeamApi, type SharedThing } from '../api'

/** A subscription with seats that the company bought: each seat is one person's, who signs in themselves. */
const target = defineModel<SharedThing | 'new' | null>('target', { required: true })
const api = useTeamApi()
const { providers } = useVendors()

/** Only tools with a sign-in have seats; an API key has none. */
const tools = computed(() => providers.value.filter((p) => p.kind === 'tool'))
const form = reactive({ name: '', provider: '', places: '3' })
const busy = ref(false)
const isNew = ref(true)
const open = computed({ get: () => target.value !== null, set: (is) => is || (target.value = null) })
const places = computed(() => Number.parseInt(form.places, 10))
const ready = computed(() => !!form.name.trim() && !!form.provider && places.value > 0)

watch(target, (next) => {
  if (!next) return
  isNew.value = next === 'new'
  if (next === 'new') Object.assign(form, { name: '', provider: tools.value[0]?.id ?? '', places: '3' })
  else Object.assign(form, { name: next.name, provider: next.provider ?? '', places: String(next.places ?? 1) })
})

async function save() {
  const at = target.value
  if (!ready.value || !at) return
  busy.value = true
  const common = { name: form.name.trim(), places: places.value }
  const work = at === 'new' ? api.addSeats({ ...common, provider: form.provider }) : api.changeSeats(at.target_id!, common)
  const saved = await attempt(work, t('common.failed'))
  busy.value = false
  if (!saved) return
  target.value = null
  toastDone(t('common.saved'))
}
</script>

<template>
  <Sheet v-model:open="open" :title="t(isNew ? 'team.seat.add' : 'team.seat.change')" :description="t('team.seat.hint')">
    <form id="tp-seats" @submit.prevent="save">
      <SelectField v-model="form.provider" :label="t('team.seat.tool')" :options="tools.map((p) => ({ value: p.id, label: p.name }))" :disabled="!isNew" />
      <TextField v-model="form.name" :label="t('common.name')" :placeholder="t('team.seat.nameExample')" maxlength="80" />
      <TextField v-model="form.places" type="number" min="1" :label="t('team.seat.places')" />
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-seats" :loading="busy" :disabled="!ready">{{ t(isNew ? 'team.seat.addAction' : 'common.save') }}</UiButton>
    </template>
  </Sheet>
</template>
