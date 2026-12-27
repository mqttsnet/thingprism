<script setup lang="ts">
import { computed, ref } from 'vue'

import type { Account } from '@/features/accounts/api'
import ProxyName from '@/features/accounts/components/ProxyName.vue'
import RegionSheet from '@/features/accounts/components/RegionSheet.vue'
import { localeOf, timezoneOf } from '@/features/accounts/region'
import { useAccountActions } from '@/features/accounts/useAccountActions'
import { useProxies } from '@/features/proxies/api'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { languageText, zoneText } from '@/shared/lib/region'
import { useNow } from '@/shared/lib/useNow'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useEnvironment, useEnvironmentApi, type EnvironmentUpdate } from '../api'
import { seenLines } from '../seen'
import SeenPanel from './SeenPanel.vue'

/** The environment of one account: what its web pages are opened with, and what a website sees of it. */
const props = defineProps<{ account: Account; editable: boolean }>()
const open = defineModel<boolean>('open', { required: true })

const id = computed(() => props.account.id)
const query = useEnvironment(id, open)
const environment = computed(() => query.data.value)
const server = useEnvironmentApi(id)
const actions = useAccountActions()
const proxies = useProxies()
const now = useNow()
const regionOpen = ref(false)
const busy = ref(false)

const exit = computed(() => (props.account.proxy_id ? proxies.byId.value.get(props.account.proxy_id)?.exit : null))
const zone = computed(() => timezoneOf(props.account, exit.value))
const language = computed(() => localeOf(props.account, exit.value))
const lines = computed(() => (environment.value ? seenLines(environment.value, exit.value?.ip, props.account.proxy_id !== null, now.value) : []))
const newAddress = computed(() => environment.value?.blocked?.code === 'environment_ip_changed')

async function set(change: EnvironmentUpdate) {
  await attempt(server.update(change), t('environment.notSaved'))
}
async function run(work: () => Promise<unknown>, fallback: string) {
  busy.value = true
  await attempt(work(), t(fallback))
  busy.value = false
}

/** A switch or choice bound to one setting; it stands where the server says it stands. */
function setting<K extends keyof EnvironmentUpdate>(name: K) {
  return computed({
    get: () => environment.value?.[name as keyof typeof environment.value] as NonNullable<EnvironmentUpdate[K]>,
    set: (value) => void set({ [name]: value } as EnvironmentUpdate),
  })
}
const webrtc = setting('webrtc_proxy_only')
const geolocation = setting('geolocation')
const proxyDown = setting('stop_when_proxy_down')
const ipChange = setting('on_ip_change')
const country = setting('stop_on_country_change')
const local = setting('block_local')
const size = computed({
  get: () => environment.value?.window.mode ?? 'auto',
  set: (mode) => environment.value && void set({ window: { ...environment.value.window, mode } }),
})
const option = <V extends string>(...values: V[]) => values.map((value) => ({ value, label: t(`environment.option.${value}`) }))
</script>

<template>
  <Sheet v-model:open="open" :title="t('environment.title', { name: account.name })" :description="t('environment.hint')" :width="760">
    <AsyncState :query="query" :what="t('environment.what')">
      <template v-if="environment">
        <Banner v-if="environment.blocked" icon="warn" class="blocked">
          {{ reasonText(environment.blocked) }}
          <template v-if="newAddress" #action>
            <UiButton kind="ink" size="s" :loading="busy" @click="run(server.acceptExit, 'environment.notSaved')">{{ t('environment.goOn') }}</UiButton>
          </template>
        </Banner>
        <div class="columns">
          <fieldset :disabled="!editable">
            <h3>{{ t('environment.network') }}</h3>
            <SettingRow dense :title="t('accounts.drawer.proxy')">
              <UiButton size="s" :disabled="!editable" @click="actions.setProxy([account])"><ProxyName :proxy-id="account.proxy_id" /></UiButton>
            </SettingRow>
            <SettingRow dense :title="t('environment.webrtc')">
              <UiSwitch v-model="webrtc" :label="t('environment.webrtc')" :disabled="!editable" />
            </SettingRow>

            <h3>{{ t('environment.region') }}</h3>
            <SettingRow dense :title="t('accounts.drawer.timezone')" :description="environment.applies.timezone ? zoneText(zone.value, now) : t('environment.asComputer')">
              <UiButton v-if="editable" kind="link" @click="regionOpen = true">{{ t(`accounts.region.how.${zone.how}`) }} · {{ t('common.change') }}</UiButton>
            </SettingRow>
            <SettingRow dense :title="t('accounts.drawer.locale')" :description="environment.applies.locale ? languageText(language.value) : t('environment.asComputer')">
              <UiButton v-if="editable" kind="link" @click="regionOpen = true">{{ t(`accounts.region.how.${language.how}`) }} · {{ t('common.change') }}</UiButton>
            </SettingRow>
            <SettingRow dense :title="t('environment.geolocation')" :description="t('environment.geolocationHint')">
              <Segmented v-model="geolocation" :label="t('environment.geolocation')" :options="option('deny', 'ask')" />
            </SettingRow>

            <h3>{{ t('environment.protection') }}</h3>
            <SettingRow dense :title="t('environment.proxyDown')" :description="proxyDown ? undefined : t('environment.neverDirect')">
              <UiSwitch v-model="proxyDown" :label="t('environment.proxyDown')" :disabled="!editable" />
            </SettingRow>
            <SettingRow dense :title="t('environment.ipChange')" :description="t('environment.sameCountry')">
              <Segmented v-model="ipChange" :label="t('environment.ipChange')" :options="option('tell', 'stop')" />
            </SettingRow>
            <SettingRow dense :title="t('environment.country')">
              <UiSwitch v-model="country" :label="t('environment.country')" :disabled="!editable" />
            </SettingRow>
            <SettingRow dense :title="t('environment.local')">
              <UiSwitch v-model="local" :label="t('environment.local')" :disabled="!editable" />
            </SettingRow>

            <h3>{{ t('environment.window') }}</h3>
            <SettingRow dense :title="t('environment.size')">
              <Segmented v-model="size" :label="t('environment.size')" :options="option('auto', 'fixed')" />
            </SettingRow>
          </fieldset>
          <SeenPanel
            :lines="lines"
            :check="environment.check ?? null"
            :busy="busy"
            :possible="environment.device_id !== null"
            @look="run(server.check, 'environment.notChecked')"
          />
        </div>
        <p class="tp-sub">{{ t('environment.next') }}</p>
      </template>
    </AsyncState>
    <RegionSheet v-model:open="regionOpen" :account="account" />
  </Sheet>
</template>

<style scoped>
.blocked {
  margin-top: 14px;
}

.columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 250px;
  gap: 26px;
}

fieldset {
  min-width: 0;
  padding: 0;
  border: 0;
}

h3 {
  margin: 18px 0 2px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
  font-weight: 600;
}

@media (max-width: 760px) {
  .columns {
    grid-template-columns: 1fr;
    gap: 8px;
  }
}
</style>
