<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { languageText, zoneText } from '@/shared/lib/region'
import { daysLeft, expiryText } from '@/shared/lib/time'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Proxy } from '../../api'
import { exitOf } from '../../state'
import { addressText } from '../../texts'
import { useProxyActions } from '../../useProxyActions'

/** 资料: the address in, the address out, and what follows from where that is. */
const props = defineProps<{ proxy: Proxy; now: Date; editable: boolean }>()
const actions = useProxyActions()
const exit = computed(() => exitOf(props.proxy))
const days = computed(() => daysLeft(props.proxy.expires_on, props.now))

async function copyIp() {
  if (!exit.value?.ip) return
  if (await copyText(exit.value.ip)) toastDone(t('ui.copied', { name: t('proxies.exitIp') }))
  else toastError(t('ui.copyBlocked'))
}
</script>

<template>
  <DrawerSection :title="t('accounts.drawer.details')">
    <dl>
      <KeyValue v-if="proxy.host" :name="t('proxies.address')">
        {{ addressText(proxy) }}
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setAddress(proxy)">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue v-if="proxy.username || proxy.password_hint" :name="t('proxies.credentials')">{{ t('proxies.credentialsKept') }}</KeyValue>
      <KeyValue v-if="editable || exit?.ip" :name="t('proxies.exitIp')">
        {{ exit?.ip ?? '—' }}
        <template v-if="exit?.ip" #action><UiButton kind="link" @click="copyIp">{{ t('common.copy') }}</UiButton></template>
      </KeyValue>
      <KeyValue v-if="exit?.isp" :name="t('proxies.isp')">{{ exit.isp }}</KeyValue>
      <KeyValue v-if="exit?.timezone" :name="t('accounts.drawer.timezone')">
        {{ zoneText(exit.timezone, now) }} <span class="tp-sub">{{ t('proxies.detected') }}</span>
      </KeyValue>
      <KeyValue v-if="exit?.locale" :name="t('accounts.drawer.locale')">
        {{ languageText(exit.locale) }} <span class="tp-sub">{{ t('proxies.detected') }}</span>
      </KeyValue>
      <KeyValue :name="t('proxies.expiry')">
        {{ days === null ? t('proxies.noExpiry') : expiryText(days) }}
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setExpiry(proxy)">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
    </dl>
  </DrawerSection>
</template>
