<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import AccountPicker from '@/features/accounts/components/AccountPicker.vue'
import { useVendors } from '@/features/accounts/vendors'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { usePoolApi, type Pool } from '../api'
import { candidates } from '../candidates'

/** 新建号池: accounts of one tool for starting it, or API keys for the gateway. */
const emit = defineEmits<{ created: [pool: Pool] }>()
const open = defineModel<boolean>('open', { required: true })

const KEYS = 'keys'
const accounts = useAccounts()
const { providers, providerName } = useVendors()
const api = usePoolApi()

const name = ref('')
const kind = ref('')
const chosen = ref<ReadonlySet<string>>(new Set())
const busy = ref(false)

const fits = computed(() => ({ use: kind.value === KEYS ? ('gateway' as const) : ('launch' as const), provider: kind.value === KEYS ? null : kind.value }))
/** Tools somebody has accounts for first: a pool of nothing helps nobody. */
const kinds = computed(() => {
  const list = accounts.data.value ?? []
  const count = (provider: string) => candidates(list, { use: 'launch', provider }).length
  return [
    ...providers.value
      .filter((p) => p.use === 'work' && p.supports.includes('switch'))
      .sort((a, b) => Number(count(b.id) > 0) - Number(count(a.id) > 0))
      .map((p) => ({ value: p.id, label: `${p.name} · ${t('pools.use.launch')}` })),
    { value: KEYS, label: `${t('pools.apiKeys')} · ${t('pools.use.gateway')}` },
  ]
})
/** Accounts that are in no pool yet; one that is moves with 「加成员」. */
const options = computed(() =>
  candidates(accounts.data.value ?? [], fits.value).filter(({ id, account }) => !account.logins.find((l) => l.account_id === id)?.pool_id),
)

watch(open, (is) => {
  if (!is) return
  name.value = ''
  kind.value = kinds.value[0]?.value ?? KEYS
})
watch([kind, open], () => (chosen.value = new Set()))

async function create() {
  busy.value = true
  const fallback = t('pools.defaultName', { tool: kind.value === KEYS ? 'API' : providerName(kind.value) })
  const body = { ...fits.value, name: name.value.trim() || fallback, account_ids: [...chosen.value] }
  const answer = await attempt(api.create(body), t('common.failed'))
  busy.value = false
  if (!answer) return
  open.value = false
  toastDone(t('pools.created', { name: answer.value.name }))
  emit('created', answer.value)
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('pools.create')" :description="t('pools.createHint')">
    <TextField v-model="name" :label="t('pools.name')" :placeholder="t('pools.nameExample')" autofocus />
    <SelectField v-model="kind" :label="t('pools.kind')" :options="kinds" />
    <AccountPicker v-model="chosen" :options="options" :label="t('pools.members')" />
    <template #footer><UiButton kind="primary" wide :loading="busy" @click="create">{{ t('pools.createAction') }}</UiButton></template>
  </Sheet>
</template>
