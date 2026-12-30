<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import TraceMiniList from '@/features/logs/components/TraceMiniList.vue'
import { countryName } from '@/shared/icons/flags'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import Banner from '@/shared/ui/Banner.vue'
import Drawer from '@/shared/ui/Drawer.vue'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Flag from '@/shared/ui/Flag.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useProxies, useProxySettings, type Proxy } from '../api'
import { exitOf, PROXY_TONES } from '../state'
import { placeText } from '../texts'
import { useProxyActions } from '../useProxyActions'
import FactsSection from './drawer/FactsSection.vue'
import LatencySection from './drawer/LatencySection.vue'
import QualitySection from './drawer/QualitySection.vue'
import UsersSection from './drawer/UsersSection.vue'

/** Everything about one proxy. */
defineProps<{ now: Date }>()
const emit = defineEmits<{ settings: []; assign: [proxy: Proxy] }>()
const id = defineModel<string | null>('id', { required: true })

const { allowed } = useWorkspace()
const canEdit = computed(() => allowed('proxies.manage'))
const proxies = useProxies()
const settings = useProxySettings()
const actions = useProxyActions()

const current = computed(() => (id.value ? proxies.byId.value.get(id.value) : undefined))
const open = computed({ get: () => !!current.value, set: (is) => is || (id.value = null) })
const proxy = useLast(() => current.value)
const isDefault = computed(() => !!proxy.value && settings.data.value?.default_proxy_id === proxy.value.id)

const exit = computed(() => proxy.value && exitOf(proxy.value))
const subtitle = computed(() => {
  const p = proxy.value
  if (!p) return ''
  if (p.state !== 'ok') return t(`proxies.state.${p.state}`)
  return [placeText(p.exit), p.latency_ms !== null && t('time.milliseconds', { value: p.latency_ms })].filter(Boolean).join(' · ')
})
const backup = computed(() => (proxy.value?.backup_id ? proxies.byId.value.get(proxy.value.backup_id)?.name : undefined))
const onDown = computed({
  get: () => proxy.value?.on_down ?? 'pause',
  set: (value) => {
    if (!proxy.value) return
    if (value === 'backup') void actions.setBackup(proxy.value)
    else void actions.change(proxy.value, { on_down: 'pause' })
  },
})

async function remove() {
  if (proxy.value && (await actions.remove(proxy.value))) id.value = null
}
</script>

<template>
  <Drawer v-model:open="open" :title="proxy?.name ?? ''">
    <template #icon>
      <Tile icon="globe"><Flag v-if="exit?.country" :country="exit.country" size="l" /></Tile>
    </template>
    <template #subtitle><StatusDot v-if="proxy" :tone="PROXY_TONES[proxy.state]" />{{ subtitle }}</template>
    <template v-if="canEdit && proxy" #actions><IconButton icon="edit" :label="t('common.rename')" @click="actions.rename(proxy)" /></template>
    <template v-if="proxy">
      <Banner v-if="proxy.state === 'changed' && proxy.pending_exit" class="changed">
        <b>
          {{ t('proxies.exitMoved', { from: countryName(proxy.exit?.country ?? ''), to: countryName(proxy.pending_exit.country ?? '') }) }}
        </b>
        <span class="tp-sub"> {{ t('proxies.exitMovedHint') }}</span>
        <template v-if="canEdit" #action><UiButton size="s" @click="actions.acceptExit(proxy)">{{ t('proxies.accept') }}</UiButton></template>
      </Banner>
      <LatencySection :proxy="proxy" :now="now" />
      <QualitySection v-if="canEdit || proxy.quality" :key="proxy.id" :proxy="proxy" :editable="canEdit" @settings="emit('settings')" />
      <FactsSection :proxy="proxy" :now="now" :editable="canEdit" />
      <UsersSection :proxy="proxy" :editable="canEdit" @assign="emit('assign', proxy)" />
      <DrawerSection :title="t('proxies.whenDown')">
        <Segmented
          v-model="onDown"
          :label="t('proxies.whenDown')"
          :options="[
            { value: 'pause', label: t('proxies.onDown.pause'), disabled: !canEdit },
            { value: 'backup', label: t('proxies.onDown.backup'), disabled: !canEdit },
          ]"
          fill
        />
        <p v-if="proxy.on_down === 'backup' && backup" class="tp-sub backup">
          {{ t('proxies.backupIs', { name: backup }) }}
          <UiButton v-if="canEdit" kind="link" @click="actions.setBackup(proxy)">{{ t('common.change') }}</UiButton>
        </p>
        <SettingRow :title="t('proxies.holdOnChange')" dense>
          <UiSwitch
            :model-value="proxy.hold_on_country_change"
            :label="t('proxies.holdOnChange')"
            :disabled="!canEdit"
            @update:model-value="(hold_on_country_change) => proxy && actions.change(proxy, { hold_on_country_change })"
          />
        </SettingRow>
      </DrawerSection>
      <TraceMiniList :ref-id="proxy.id" area="proxy" :now="now" />
      <div v-if="canEdit" class="foot">
        <UiButton icon="radar" @click="actions.check(proxy)">{{ t('proxies.checkAgain') }}</UiButton>
        <UiButton v-if="!isDefault" icon="star" @click="actions.makeDefault(proxy)">{{ t('proxies.makeDefault') }}</UiButton>
        <UiButton icon="trash" @click="remove">{{ t('common.remove') }}</UiButton>
      </div>
    </template>
  </Drawer>
</template>

<style scoped>
.changed {
  margin-bottom: 22px;
}

.backup {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 8px 0;
}

.foot {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
