<script setup lang="ts">
import { computed, ref } from 'vue'

import { useDevices } from '@/features/devices/api'
import { readyDevices } from '@/features/devices/rights'
import { usePools } from '@/features/pools/api'
import { useProxies } from '@/features/proxies/api'
import { vendor as vendorExtras } from '@/providers/registry'
import { t } from '@/shared/i18n/text'
import RadioList from '@/shared/ui/RadioList.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account, LoginMethod } from '../../api'
import { methodOf, METHOD_ICONS, otherMethods, type SignInForm } from '../../signInForm'
import type { Provider, VendorInfo } from '../../vendors'
import ColorButton from '../ColorButton.vue'
import EnvironmentLine from './EnvironmentLine.vue'
import UseChoice from './UseChoice.vue'
import WhereChoice from './WhereChoice.vue'

/**
 * What a new account is called, its way out and what it is for; and for every sign-in where it happens.
 * What few people need is folded away.
 */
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

const pools = usePools()
const proxies = useProxies()
const devices = useDevices()

const isKey = computed(() => props.provider.kind === 'api')
const method = computed({ get: () => methodOf(form.value, props.provider), set: (value: LoginMethod) => (form.value.method = value) })
const byBrowser = computed(() => props.provider.login_methods.includes('browser'))
const others = computed(() =>
  otherMethods(props.provider, props.seat).map((value) => ({
    value,
    label: t(`signIn.method.${value}.label`),
    hint: t(`signIn.method.${value}.hint`),
    icon: METHOD_ICONS[value],
  })),
)
const opened = ref(false)
const showOthers = computed(() => others.value.length > (byBrowser.value ? 0 : 1) && (!byBrowser.value || opened.value))
const hint = computed(() => vendorExtras(props.provider.id).signInHints?.[method.value])

/** A gateway takes a key from a pool; pools of tools are filled on their own page. */
const poolOptions = computed(() => [
  { value: '', label: t('signIn.noPool') },
  ...(pools.data.value ?? []).filter((p) => p.use === 'gateway').map((p) => ({ value: p.id, label: p.name })),
])
const proxyOptions = computed(() => [
  { value: '', label: t('accounts.direct') },
  ...(proxies.data.value ?? []).filter((p) => p.state !== 'down').map((p) => ({ value: p.id, label: p.name })),
])
const proxy = computed(() => {
  const id = props.account ? props.account.proxy_id : form.value.proxyId
  return id ? proxies.byId.value.get(id) : undefined
})
/** Asked only when there is a choice; the server takes this computer otherwise. */
const computers = computed(() => (isKey.value ? [] : readyDevices(devices.data.value ?? [], 'manage')))
const noComputer = computed(() => !isKey.value && devices.isSuccess.value && computers.value.length === 0)
const device = computed({ get: () => form.value.deviceId || (computers.value[0]?.id ?? ''), set: (id) => (form.value.deviceId = id) })
</script>

<template>
  <SelectField v-if="keyVendors" v-model="keyVendor" :label="t('signIn.keyVendor')" :options="keyVendors" />
  <template v-if="!account">
    <div class="pair">
      <TextField v-model="form.name" :label="t('signIn.nameOptional')" :placeholder="t('signIn.nameExample')">
        <ColorButton v-model="color" look="dot" />
      </TextField>
      <SelectField v-model="form.proxyId" :label="t('signIn.proxy')" :options="proxyOptions" />
    </div>
    <EnvironmentLine v-if="!isKey" :proxy="proxy" />
    <SelectField v-if="isKey" v-model="form.poolId" :label="t('signIn.pool')" :options="poolOptions" />
  </template>
  <UseChoice v-if="!account && !seat && !isKey && vendor?.work && vendor.chat" v-model="form.uses" :vendor="vendor" />
  <SelectField
    v-if="computers.length > 1"
    v-model="device"
    :label="t('signIn.computer')"
    :options="computers.map((d) => ({ value: d.id, label: d.name }))"
  />

  <WhereChoice v-if="byBrowser" v-model="form" :provider="provider" :proxy-name="proxy?.name ?? ''" />
  <UiButton v-if="byBrowser && others.length" kind="link" :icon="opened ? 'down' : 'next'" :aria-expanded="opened" class="more" @click="opened = !opened">
    {{ t('signIn.others') }}
  </UiButton>
  <RadioList v-if="showOthers" v-model="method" :options="others" :label="t('signIn.how')" :hide-label="byBrowser" />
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
    reveal
  />
  <p v-if="noComputer" class="tp-sub tp-warn hint">{{ t('signIn.noComputer') }}</p>
</template>

<style scoped>
.hint {
  margin-top: 10px;
}

.more {
  margin-top: 14px;
}

.pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 0 12px;
}
</style>
