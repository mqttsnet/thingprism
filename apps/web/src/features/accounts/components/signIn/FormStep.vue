<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useComputers } from '@/features/devices/useComputers'
import { usePools } from '@/features/pools/api'
import { useProxies, useProxySettings } from '@/features/proxies/api'
import { useProxyOptions } from '@/features/proxies/useProxyOptions'
import { vendor as vendorExtras } from '@/providers/registry'
import { t } from '@/shared/i18n/text'
import Banner from '@/shared/ui/Banner.vue'
import RadioList from '@/shared/ui/RadioList.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account, LoginMethod } from '../../api'
import { enumOptionsOf, methodOf, METHOD_ICONS, missing, otherMethods, type SignInForm } from '../../signInForm'
import { ignoresProxy, ignoresProxyText, type Provider, type VendorInfo } from '../../vendors'
import AddressField from '../AddressField.vue'
import ColorButton from '../ColorButton.vue'
import EnvironmentLine from './EnvironmentLine.vue'
import KeyCheck from './KeyCheck.vue'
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
  /** A link has brought the key: where it goes, which is not to be changed. */
  offeredFor?: string
}>()
const form = defineModel<SignInForm>({ required: true })
const keyVendor = defineModel<string>('keyVendor', { default: '' })
const color = defineModel<string>('color', { required: true })

const pools = usePools()
const proxies = useProxies()
const { ready, lacks } = useComputers('manage')

const isKey = computed(() => props.provider.kind === 'api')
const method = computed({ get: () => methodOf(form.value, props.provider), set: (value: LoginMethod) => (form.value.method = value) })
/** Asked only when there is a choice; the server takes this computer otherwise. */
const computers = computed(() => (isKey.value ? [] : ready.value))
const chosenComputer = computed(() => computers.value.find((d) => d.id === form.value.deviceId) ?? computers.value[0])
const device = computed({
  get: () => chosenComputer.value?.id ?? '',
  set: (id) => {
    form.value.deviceId = id
    if (form.value.method === 'existing' && !chosenComputer.value?.own) form.value.method = ''
  },
})
const byBrowser = computed(() => props.provider.login_methods.includes('browser'))
const others = computed(() =>
  otherMethods(props.provider, { seat: props.seat, own: chosenComputer.value?.own ?? true }).map((value) => ({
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
const ways = useProxyOptions()
const UNSETTLED = 'default'
const proxyOptions = computed(() => (form.value.proxyId === null ? [{ value: UNSETTLED, label: t('signIn.proxyUsual'), icon: 'globe' }, ...ways.value] : ways.value))
/** 新账号默认出口, as soon as it is known; what somebody has chosen stays. */
const settings = useProxySettings()
watch(
  () => [settings.data.value, proxies.data.value] as const,
  ([known, list]) => {
    if (!known || !list || form.value.proxyId !== null) return
    const usual = known.default_proxy_id ?? ''
    // One that is not in the list is left to the server: "direct" is said only where that is so.
    if (!usual || proxies.byId.value.has(usual)) form.value.proxyId = usual
  },
  { immediate: true },
)
const proxyId = computed({ get: () => form.value.proxyId ?? UNSETTLED, set: (id) => (form.value.proxyId = id === UNSETTLED ? null : id) })
const proxy = computed(() => {
  const id = props.account ? props.account.proxy_id : form.value.proxyId
  return id ? proxies.byId.value.get(id) : undefined
})
/** The tool of this account that would not keep to the proxy. */
const deaf = computed(() => [props.provider, form.value.uses.work ? props.vendor?.work : undefined].find(ignoresProxy))

const enumFields = computed(() => enumOptionsOf(props.provider))
const optionValue = (key: string, fallback: string) => form.value.options[key] || fallback
const setOption = (key: string, value: string) => {
  form.value.options = { ...form.value.options, [key]: value }
}
const optionLabel = (key: string, value: string) => (key === 'speaks' ? t(`signIn.protocols.${value}`) : value)
const fieldLabel = (key: string, title: string) => (key === 'speaks' ? t('signIn.protocol') : title)
</script>

<template>
  <Banner v-if="offeredFor" icon="globe" class="offered">
    <b>{{ t('accounts.offer.title', { host: offeredFor }) }}</b>
    <span class="tp-sub">{{ t('accounts.offer.hint', { host: offeredFor }) }}</span>
  </Banner>
  <SelectField v-if="keyVendors" v-model="keyVendor" :label="t('signIn.keyVendor')" :options="keyVendors" />
  <template v-if="!account">
    <div class="pair">
      <TextField v-model="form.name" :label="t('signIn.nameOptional')" :placeholder="t('signIn.nameExample')">
        <ColorButton v-model="color" look="dot" />
      </TextField>
      <SelectField v-model="proxyId" :label="t('signIn.proxy')" :options="proxyOptions" />
    </div>
    <EnvironmentLine v-if="!isKey" :proxy="proxy" />
    <p v-if="proxy && deaf" class="tp-sub tp-warn hint">{{ ignoresProxyText(deaf) }}</p>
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
  <RadioList v-if="showOthers" v-model="method" :options="others" :label="t(byBrowser ? 'signIn.others' : 'signIn.how')" :hide-label="byBrowser" />
  <p v-if="hint" class="tp-sub hint">{{ t(hint) }}</p>

  <AddressField v-if="(provider.needs_base_url || isKey) && !offeredFor" v-model="form.baseUrl" :provider="provider" />
  <SelectField
    v-for="field in enumFields"
    :key="field.key"
    :model-value="optionValue(field.key, field.defaultValue)"
    :label="fieldLabel(field.key, field.title)"
    :options="field.values.map((value) => ({ value, label: optionLabel(field.key, value) }))"
    @update:model-value="(value) => setOption(field.key, value)"
  />
  <TextField
    v-if="method === 'api_key'"
    v-model="form.apiKey"
    :label="t('signIn.apiKey')"
    :hint="t(provider.needs_base_url ? 'signIn.check.noKey' : 'signIn.keyHint')"
    type="password"
    autocomplete="off"
    mono
    reveal
  />
  <KeyCheck v-if="isKey" v-model="form" :provider="provider" :disabled="!!missing(form, provider)" />
  <p v-if="!isKey && lacks" class="tp-sub tp-warn hint">{{ t(lacks === 'computer' ? 'devices.connect.first' : 'signIn.noComputer') }}</p>
</template>

<style scoped>
.offered {
  margin-bottom: 4px;
}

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
