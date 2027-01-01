<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
import { listText, t } from '@/shared/i18n/text'
import { daysLeft, expiryText } from '@/shared/lib/time'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountModels, useAccounts, type Account } from '../../api'
import { colorName, useAccountColors } from '../../colors'
import { mainWindows } from '../../quota'
import { enumOptionsOf } from '../../signInForm'
import { accountHint } from '../../state'
import { useAccountActions } from '../../useAccountActions'
import { useVendors } from '../../vendors'
import ColorButton from '../ColorButton.vue'
import EndpointSheet from './EndpointSheet.vue'

/** 资料: how to recognise the account, and what people wrote about it. */
const props = defineProps<{ account: Account; now: Date; editable: boolean }>()
const actions = useAccountActions()
const preferences = usePreferences()
const hex = useAccountColors()
const { shared } = useAccounts()
const { providerById } = useVendors()
const editingEndpoint = ref(false)

/** Follows the slider; the server hears of it when a colour is chosen. */
const color = ref(props.account.color)
watch(
  () => [props.account.id, props.account.color] as const,
  ([, saved]) => (color.value = saved),
)
async function setColor(next: string) {
  if (next !== props.account.color && !(await actions.change(props.account, { color: next }))) color.value = props.account.color
}

/** Only some services tell it. */
const balance = computed(() => props.account.kind === 'api' && mainWindows(props.account).some((w) => w.amount != null))

const SOON_DAYS = 7
const expiryDays = computed(() => daysLeft(props.account.expires_on, props.now))
const expiryLabel = computed(() => {
  if (!props.account.expires_on) return t('accounts.drawer.noExpiry')
  return expiryDays.value !== null ? `${props.account.expires_on} · ${expiryText(expiryDays.value)}` : props.account.expires_on
})
const protocolField = computed(() => {
  const provider = providerById.value.get(props.account.provider)
  return provider ? enumOptionsOf(provider).find((f) => f.key === 'speaks') : undefined
})
/** Of a service that lists its models nothing has to be typed; what was typed before can still be taken away. */
const { data: models } = useAccountModels(() => (props.account.kind === 'api' ? props.account.id : null))
const protocolLabel = computed(() => {
  const field = protocolField.value
  if (!field) return ''
  const raw = props.account.options?.speaks
  const current = typeof raw === 'string' && field.values.includes(raw) ? raw : field.defaultValue
  return t(`signIn.protocols.${current}`)
})
</script>

<template>
  <DrawerSection :title="t('accounts.drawer.details')">
    <dl>
      <KeyValue :name="t('accounts.color.name')">
        <i class="dot" :style="{ background: hex(color) }" />{{ colorName(color) }}
        <template v-if="editable" #action><ColorButton v-model="color" look="link" :account-id="account.id" @commit="setColor" /></template>
      </KeyValue>
      <KeyValue v-if="accountHint(account, true)" :name="t(account.email ? 'accounts.drawer.email' : 'accounts.drawer.key')">
        {{ accountHint(account, preferences.hideEmails) }}
      </KeyValue>
      <KeyValue v-if="account.vendor_workspace && shared.has(account.id)" :name="t('accounts.drawer.vendorWorkspace')">{{ account.vendor_workspace }}</KeyValue>
      <KeyValue v-if="account.kind === 'api' || account.base_url" :name="t('accounts.drawer.address')">
        {{ account.base_url || t('accounts.drawer.officialAddress') }}
        <template v-if="editable && account.kind === 'api'" #action>
          <UiButton kind="link" @click="editingEndpoint = true">{{ t('common.change') }}</UiButton>
        </template>
      </KeyValue>
      <KeyValue v-if="protocolField" :name="t('accounts.drawer.protocol')">
        {{ protocolLabel }}
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setProtocol(account)">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue v-if="models && (!models.listed || models.typed.length)" :name="t('accounts.models.name')">
        {{ listText(models.typed) || t('accounts.models.none') }}
        <template v-if="editable" #action>
          <UiButton kind="link" @click="actions.typeModels(account, models.typed)">{{ t(models.typed.length ? 'common.change' : 'accounts.models.type') }}</UiButton>
        </template>
      </KeyValue>
      <KeyValue v-if="actions.canApplyToCli(account)" :name="t('accounts.drawer.cliSwitch')">
        {{ t('accounts.drawer.cliSwitchHint') }}
        <template #action><UiButton kind="link" @click="actions.applyToCli(account)">{{ t('accounts.action.applyCli') }}</UiButton></template>
      </KeyValue>
      <KeyValue v-if="editable && (balance || account.balance_alert)" :name="t('accounts.balanceAlert.name')">
        {{ account.balance_alert ? t('accounts.balanceAlert.below', { amount: account.balance_alert }) : t('accounts.balanceAlert.off') }}
        <template #action><UiButton kind="link" @click="actions.setBalanceAlert(account)">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue v-if="account.plan" :name="t('accounts.drawer.plan')">{{ account.plan }}</KeyValue>
      <KeyValue v-if="editable || account.expires_on" :name="t('accounts.drawer.expiresOn')">
        <span :class="{ 'tp-warn': (expiryDays ?? Infinity) <= SOON_DAYS }">{{ expiryLabel }}</span>
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setExpiry(account)">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue :name="t('accounts.drawer.tags')">
        {{ listText(account.tags) || t('common.none') }}
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setTags(account)">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue :name="t('accounts.drawer.note')">
        {{ account.note || t('common.none') }}
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setNote(account)">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
    </dl>
    <EndpointSheet v-if="editable && account.kind === 'api'" v-model:open="editingEndpoint" :account="account" />
  </DrawerSection>
</template>

<style scoped>
.dot {
  display: inline-block;
  width: 11px;
  height: 11px;
  margin-right: 7px;
  border-radius: 50%;
  vertical-align: -1px;
}
</style>
