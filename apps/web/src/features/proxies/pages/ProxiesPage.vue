<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { countryName } from '@/shared/icons/flags'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useProxies, useProxySettings, type Proxy } from '../api'
import AddProxySheet from '../components/AddProxySheet.vue'
import AssignSheet from '../components/AssignSheet.vue'
import CheckSettings from '../components/CheckSettings.vue'
import PasteSheet from '../components/PasteSheet.vue'
import ProxyDrawer from '../components/ProxyDrawer.vue'
import ProxyTable from '../components/ProxyTable.vue'
import { countriesOf, crowded, exitOf } from '../state'
import { useProxyActions } from '../useProxyActions'

/** 代理: the ways out, whether they work and how clean they are, and who uses which. */
const { allowed } = useWorkspace()
const canEdit = computed(() => allowed('proxies.manage'))
const proxies = useProxies()
const accounts = useAccounts()
const settings = useProxySettings()
const now = useNow()
const actions = useProxyActions()

const current = useQueryParam('id')
const adding = ref(false)
const pasting = ref(false)
const configuring = ref(false)
const assigning = ref<Proxy | null>(null)
const checking = ref(false)

const list = computed(() => proxies.data.value ?? [])
const countries = computed(() => countriesOf(list.value))
const chosen = ref('')
/** A country that is gone from the list no longer filters it. */
const country = computed({ get: () => (countries.value.some((c) => c.country === chosen.value) ? chosen.value : ''), set: (c) => (chosen.value = c) })
const shown = computed(() => list.value.filter((p) => !country.value || exitOf(p)?.country === country.value))
const shared = computed(() => (country.value ? null : crowded(list.value, accounts.data.value ?? [])))

const checkedText = computed(() => {
  const minutes = settings.data.value?.interval_minutes
  const last = list.value.flatMap((p) => p.checked_at ?? []).sort().at(-1)
  return [
    minutes === undefined ? '' : minutes ? t('proxies.every', { count: minutes }) : t('proxies.notAutomatic'),
    last ? sinceText(last, now.value) : '',
  ]
    .filter(Boolean)
    .join(' · ')
})
const defaultName = computed(() => {
  const id = settings.data.value?.default_proxy_id
  return (id && proxies.byId.value.get(id)?.name) || t('accounts.direct')
})

async function checkAll() {
  checking.value = true
  await actions.check()
  checking.value = false
}
</script>

<template>
  <PageHead :title="t('nav.proxies')" :count="proxies.data.value?.length">
    <template v-if="canEdit">
      <UiButton v-if="list.length" icon="radar" :loading="checking" @click="checkAll">{{ t('proxies.checkAll') }}</UiButton>
      <UiButton icon="copy" @click="pasting = true">{{ t('proxies.paste') }}</UiButton>
      <UiButton kind="primary" icon="plus" @click="adding = true">{{ t('proxies.add') }}</UiButton>
    </template>
  </PageHead>
  <AsyncState :query="proxies" :what="t('nav.proxies')">
    <EmptyState v-if="!list.length" icon="globe" :title="t('proxies.emptyTitle')" :description="t('proxies.emptyHint')" />
    <template v-else>
      <div class="bar">
        <PillFilter
          v-model="country"
          :label="t('proxies.country')"
          :options="[
            { value: '', label: t('common.all') },
            ...countries.map((c) => ({ value: c.country, label: countryName(c.country), country: c.country, count: c.count })),
          ]"
        />
        <span class="tp-spacer" />
        <UiButton v-if="checkedText" kind="link" icon="clock" @click="configuring = true">{{ checkedText }}</UiButton>
      </div>
      <Banner v-if="shared" icon="users" class="shared">
        <b>{{ t('proxies.sharedBy', { count: shared.count, name: shared.proxy.name }) }}</b>
        <span class="tp-sub"> {{ t('proxies.sharedHint') }}</span>
        <template v-if="canEdit" #action><UiButton size="s" @click="actions.distribute">{{ t('proxies.distribute') }}</UiButton></template>
      </Banner>
      <div class="tp-scroll tp-table-box list">
        <ProxyTable
          :proxies="shown"
          :now="now"
          :current="current"
          :checking="checking"
          :editable="canEdit"
          @open="(id) => (current = current === id ? null : id)"
          @assign="(proxy) => (assigning = proxy)"
        />
      </div>
      <SettingRow v-if="settings.data.value" icon="globe" :title="t('proxies.defaultTitle')" :description="t('proxies.defaultHint')">
        <UiButton v-if="canEdit" @click="actions.setDefault">{{ defaultName }}</UiButton>
        <span v-else class="tp-sub">{{ defaultName }}</span>
      </SettingRow>
    </template>
  </AsyncState>

  <ProxyDrawer v-model:id="current" :now="now" @settings="configuring = true" @assign="(proxy) => (assigning = proxy)" />
  <AddProxySheet v-model:open="adding" @added="(proxy) => (current = proxy.id)" />
  <PasteSheet v-model:open="pasting" />
  <CheckSettings v-model:open="configuring" />
  <AssignSheet v-model:proxy="assigning" />
</template>

<style scoped>
.bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 14px 0 8px;
}

.shared {
  flex: none;
  margin-bottom: 6px;
}

.list {
  margin: 0 -10px;
}
</style>
