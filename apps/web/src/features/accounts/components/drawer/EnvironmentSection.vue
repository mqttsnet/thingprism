<script setup lang="ts">
import { computed, ref } from 'vue'

import { useDevices } from '@/features/devices/api'
import { useProxies } from '@/features/proxies/api'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { languageText, zoneText } from '@/shared/lib/region'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account } from '../../api'
import { localeOf, timezoneOf } from '../../region'
import { useAccountActions } from '../../useAccountActions'
import ProxyName from '../ProxyName.vue'
import RegionSheet from '../RegionSheet.vue'

/** What surrounds an account and stays the same for it: its space, address, zone, language, computer. */
const props = defineProps<{ account: Account; now: Date; editable: boolean }>()
const actions = useAccountActions()
const proxies = useProxies()
const devices = useDevices()
const regionOpen = ref(false)

const exit = computed(() => (props.account.proxy_id ? proxies.byId.value.get(props.account.proxy_id)?.exit : null))
const zone = computed(() => timezoneOf(props.account, exit.value))
const language = computed(() => localeOf(props.account, exit.value))
const device = computed(() => (props.account.device_id ? devices.byId.value.get(props.account.device_id)?.name : undefined))
</script>

<template>
  <DrawerSection :title="t('accounts.drawer.environment')">
    <template #action>
      <span class="tp-sub" :class="{ 'tp-warn': account.environment_note }">
        {{ account.environment_note ? reasonText(account.environment_note) : t('accounts.drawer.unchanged') }}
      </span>
    </template>
    <dl>
      <KeyValue :name="t('accounts.drawer.space')">{{ t('accounts.drawer.spaceOwn') }}</KeyValue>
      <KeyValue v-if="account.identity_hint" :name="t('accounts.drawer.identity')">
        <span :title="t('accounts.drawer.identityHint')">
          <code>{{ account.identity_hint }}</code> <span class="tp-sub">{{ t('accounts.drawer.identityOfficial') }}</span>
        </span>
      </KeyValue>
      <KeyValue :name="t('accounts.drawer.proxy')">
        <ProxyName :proxy-id="account.proxy_id" />
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setProxy([account])">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue :name="t('accounts.drawer.timezone')">
        {{ zoneText(zone.value, now) }} <span class="tp-sub">{{ t(`accounts.region.how.${zone.how}`) }}</span>
        <template v-if="editable" #action><UiButton kind="link" @click="regionOpen = true">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue :name="t('accounts.drawer.locale')">
        {{ languageText(language.value) }} <span class="tp-sub">{{ t(`accounts.region.how.${language.how}`) }}</span>
        <template v-if="editable" #action><UiButton kind="link" @click="regionOpen = true">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
      <KeyValue v-if="device" :name="t('accounts.drawer.device')">{{ device }}</KeyValue>
    </dl>
    <RegionSheet v-model:open="regionOpen" :account="account" />
  </DrawerSection>
</template>
