<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useVendors } from '@/features/accounts/vendors'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import Drawer from '@/shared/ui/Drawer.vue'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useDevices } from '../api'
import { may } from '../rights'
import { deviceIcon, routeText } from '../routesText'
import { useDeviceActions } from '../useDeviceActions'
import RouteList from './RouteList.vue'

/** One computer: the way to it, what may be done on it, and which tools it has. */
const id = defineModel<string | null>('id', { required: true })
const { canEdit } = useWorkspace()
const devices = useDevices()
const { providerName } = useVendors()
const actions = useDeviceActions()

const current = computed(() => (id.value ? devices.byId.value.get(id.value) : undefined))
const open = computed({ get: () => !!current.value, set: (is) => is || (id.value = null) })
const device = useLast(() => current.value)

const RIGHTS = ['view', 'run', 'manage'] as const
/** Only its owner decides about it. A paired computer decides itself; that is only shown here. */
const mine = computed(() => canEdit.value && (device.value?.mine ?? false))
const manageable = computed(() => canEdit.value && !!device.value && may(device.value, 'manage'))
/** Another version, or a clock that is wrong. */
const faults = computed(() => [device.value?.problem, device.value?.clock].map((r) => reasonText(r)).filter(Boolean))
const where = (path: string | null | undefined) => path || t('devices.notFound')

function disconnect() {
  if (device.value) actions.disconnect(device.value)
  id.value = null
}
</script>

<template>
  <Drawer v-model:open="open" :title="device?.name ?? ''">
    <template #icon><Tile v-if="device" :icon="deviceIcon(device)" /></template>
    <template #subtitle>
      <template v-if="device"><StatusDot :tone="device.online ? 'ok' : 'off'" />{{ device.online ? routeText(device) || device.os : t('devices.unreachable') }}</template>
    </template>
    <template v-if="mine && device" #actions><IconButton icon="edit" :label="t('common.rename')" @click="actions.rename(device)" /></template>
    <template v-if="device">
      <p v-for="fault in faults" :key="fault" class="tp-sub tp-warn note">{{ fault }}</p>
      <DrawerSection v-if="!device.is_this && device.routes.length" :title="t('devices.howToReach')">
        <RouteList :device="device" />
        <p class="tp-sub note">{{ t('devices.switches') }}</p>
      </DrawerSection>

      <DrawerSection v-if="device.granted" :title="t('devices.mayThere')">
        <SettingRow v-for="right in RIGHTS" :key="right" :title="t(`devices.right.${right}`)" dense>
          <span class="tp-sub">{{ t(device.granted[right] ? 'devices.allowed' : 'devices.refused') }}</span>
        </SettingRow>
        <p class="tp-sub note">{{ t('devices.decidedThere') }}</p>
      </DrawerSection>
      <DrawerSection v-if="mine" :title="t('nav.team')">
        <SettingRow :title="t('devices.shared')" :description="t('devices.sharedHint')" dense>
          <UiSwitch :model-value="device.access === 'workspace'" :label="t('devices.shared')" @update:model-value="(on) => device && actions.share(device, on)" />
        </SettingRow>
        <template v-if="device.access === 'workspace'">
          <SettingRow v-for="right in RIGHTS" :key="right" :title="t(`devices.right.${right}`)" dense>
            <UiSwitch :model-value="device.allow[right]" :label="t(`devices.right.${right}`)" @update:model-value="(on) => device && actions.allow(device, right, on)" />
          </SettingRow>
        </template>
      </DrawerSection>

      <DrawerSection v-if="device.tools.length" :title="t('devices.installed')">
        <dl>
          <KeyValue v-for="tool in device.tools" :key="`${tool.provider}/${tool.mode}`" :name="providerName(tool.provider)">
            {{ tool.version ?? '' }} <code class="tp-sub">{{ where(tool.path) }}</code>
          </KeyValue>
        </dl>
      </DrawerSection>
      <div v-if="manageable" class="foot">
        <UiButton v-if="device.online" icon="radar" @click="actions.scan(device)">{{ t('devices.scan') }}</UiButton>
        <UiButton v-if="mine && !device.is_this" icon="trash" @click="disconnect">{{ t('devices.disconnect') }}</UiButton>
      </div>
    </template>
  </Drawer>
</template>

<style scoped>
.note {
  margin-top: 10px;
}

code {
  word-break: break-all;
}

.foot {
  display: flex;
  gap: 8px;
}
</style>
