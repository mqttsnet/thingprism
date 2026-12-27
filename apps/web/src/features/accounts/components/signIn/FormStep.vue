<script setup lang="ts">
import { computed } from 'vue'

import { useDevices } from '@/features/devices/api'
import { readyDevices } from '@/features/devices/rights'
import { usePools } from '@/features/pools/api'
import { useProxies } from '@/features/proxies/api'
import { vendor as vendorExtras } from '@/providers/registry'
import { t } from '@/shared/i18n/text'
import RadioList from '@/shared/ui/RadioList.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import TextField from '@/shared/ui/TextField.vue'

import type { Account, LoginMethod } from '../../api'
import { methodOf, type SignInForm } from '../../signInForm'
import type { Provider, VendorInfo } from '../../vendors'
import ColorButton from '../ColorButton.vue'
import UseChoice from './UseChoice.vue'

/** How to sign in, and for a new account what it is called, what it is for and where it belongs. */
const props = defineProps<{
  /** What is signed in to now. */
  provider: Provider
  vendor?: VendorInfo
  /** Another login of this account: nothing about the account itself is asked then. */
  account: Account | null
  /** A seat of the company: what it is called and where it belongs is settled. */
  seat?: boolean
  /** Who a key is from, when it is given to the gateway. */
  keyVendors?: readonly { value: string; label: string }[]
}>()
const form = defineModel<SignInForm>({ required: true })
const keyVendor = defineModel<string>('keyVendor', { default: '' })
const color = defineModel<string>('color', { required: true })

const METHOD_ICONS: Record<LoginMethod, string> = {
  browser: 'globe',
  link: 'copy',
  device_code: 'cards',
  api_key: 'key',
  existing: 'laptop',
  app: 'open',
  window: 'open',
}

const pools = usePools()
const proxies = useProxies()
const devices = useDevices()

const isKey = computed(() => props.provider.kind === 'api')
const method = computed({ get: () => methodOf(form.value, props.provider), set: (value) => (form.value.method = value) })
const methods = computed(() =>
  props.provider.login_methods
    // A seat is a person's sign-in, never a key.
    .filter((value) => !props.seat || value !== 'api_key')
    .map((value) => ({
    value,
    label: t(`signIn.method.${value}.label`),
    hint: t(`signIn.method.${value}.hint`),
    icon: METHOD_ICONS[value],
  })),
)
const hint = computed(() => vendorExtras(props.provider.id).signInHints?.[method.value])

const poolOptions = computed(() => [
  { value: '', label: t('signIn.noPool') },
  ...(pools.data.value ?? [])
    .filter((p) => (isKey.value ? p.use === 'gateway' : p.provider === props.provider.id))
    .map((p) => ({ value: p.id, label: p.name })),
])
const proxyOptions = computed(() => [
  { value: '', label: t('accounts.direct') },
  ...(proxies.data.value ?? []).filter((p) => p.state !== 'down').map((p) => ({ value: p.id, label: p.name })),
])
/** Asked only when there is a choice; the server takes this computer otherwise. */
const computers = computed(() => (isKey.value ? [] : readyDevices(devices.data.value ?? [], 'manage')))
const noComputer = computed(() => !isKey.value && devices.isSuccess.value && computers.value.length === 0)
const device = computed({ get: () => form.value.deviceId || (computers.value[0]?.id ?? ''), set: (id) => (form.value.deviceId = id) })
</script>

<template>
  <SelectField v-if="keyVendors" v-model="keyVendor" :label="t('signIn.keyVendor')" :options="keyVendors" />
  <TextField v-if="!account" v-model="form.name" :label="t('signIn.nameOptional')" :placeholder="t('signIn.nameExample')">
    <ColorButton v-model="color" look="dot" />
  </TextField>
  <UseChoice v-if="!account && !seat && !isKey && vendor?.work && vendor.chat" v-model="form.uses" :vendor="vendor" />

  <RadioList v-if="methods.length > 1" v-model="method" :options="methods" :label="t('signIn.how')" />
  <p v-if="hint" class="tp-sub hint">{{ t(hint) }}</p>

  <TextField
    v-if="provider.needs_base_url"
    v-model="form.baseUrl"
    :label="t('signIn.address')"
    :placeholder="t('signIn.addressExample')"
    type="url"
    mono
  />
  <TextField
    v-if="method === 'api_key'"
    v-model="form.apiKey"
    :label="t('signIn.apiKey')"
    :hint="t('signIn.keyHint')"
    type="password"
    autocomplete="off"
    mono
  />

  <div v-if="!account" class="pair">
    <SelectField v-if="provider.use !== 'chat' && !seat" v-model="form.poolId" :label="t('signIn.pool')" :options="poolOptions" />
    <SelectField v-model="form.proxyId" :label="t('signIn.proxy')" :options="proxyOptions" />
  </div>
  <SelectField
    v-if="computers.length > 1"
    v-model="device"
    :label="t('signIn.computer')"
    :options="computers.map((d) => ({ value: d.id, label: d.name }))"
  />
  <p v-if="noComputer" class="tp-sub tp-warn hint">{{ t('signIn.noComputer') }}</p>
</template>

<style scoped>
.hint {
  margin-top: 10px;
}

.pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 0 12px;
}
</style>
