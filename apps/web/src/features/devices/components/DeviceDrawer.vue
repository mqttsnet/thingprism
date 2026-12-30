<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useVendors } from '@/features/accounts/vendors'
import ToolSection from '@/features/customTools/components/ToolSection.vue'
import TraceMiniList from '@/features/logs/components/TraceMiniList.vue'
import DeviceWindows from '@/features/terminal/components/DeviceWindows.vue'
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
import { canStayAwake } from '../awake'
import { may } from '../rights'
import { deviceIcon } from '../icon'
import { useDeviceActions } from '../useDeviceActions'
import AwakeSetting from './AwakeSetting.vue'
import DeviceAccounts from './DeviceAccounts.vue'

/** One computer: what the team may do on it, and which tools it has. */
const id = defineModel<string | null>('id', { required: true })
const { canEdit } = useWorkspace()
const devices = useDevices()
const { providerName } = useVendors()
const actions = useDeviceActions()

const current = computed(() => (id.value ? devices.byId.value.get(id.value) : undefined))
const open = computed({ get: () => !!current.value, set: (is) => is || (id.value = null) })
const device = useLast(() => current.value)

const RIGHTS = ['view', 'run', 'manage'] as const
/** Only its owner decides about it. */
const mine = computed(() => canEdit.value && (device.value?.own ?? false))
const manageable = computed(() => canEdit.value && !!device.value && may(device.value, 'manage'))
/** Another version, or a clock that is wrong. */
const faults = computed(() => [device.value?.problem, device.value?.clock].map((r) => reasonText(r)).filter(Boolean))
const where = (path: string | null | undefined) => path || t('devices.notFound')

async function disconnect() {
  if (device.value && (await actions.disconnect(device.value))) id.value = null
}
</script>

<template>
  <Drawer v-model:open="open" :title="device?.name ?? ''">
    <template #icon><Tile v-if="device" :icon="deviceIcon(device)" /></template>
    <template #subtitle>
      <template v-if="device"><StatusDot :tone="device.online ? 'ok' : 'off'" />{{ device.online ? device.os : t('devices.unreachable') }}</template>
    </template>
    <template v-if="mine && device" #actions><IconButton icon="edit" :label="t('common.rename')" @click="actions.rename(device)" /></template>
    <template v-if="device">
      <p v-for="fault in faults" :key="fault" class="tp-sub tp-warn note">{{ fault }}</p>
      <DeviceWindows :device="device" :editable="canEdit" />
      <DeviceAccounts :device-id="device.id" />

      <DrawerSection v-if="mine && canStayAwake(device)" :title="t('devices.sleep')"><AwakeSetting :device="device" dense /></DrawerSection>

      <!-- The computer the server runs on holds what belongs to everybody; it is never lent. -->
      <DrawerSection v-if="mine && device.kind !== 'embedded'" :title="t('nav.team')">
        <SettingRow :title="t('devices.shared')" :description="t(device.access === 'workspace' ? 'devices.sharedMeans' : 'devices.sharedHint')" dense>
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
      <ToolSection v-if="mine && !device.container" :key="device.id" :device-id="device.id" />
      <TraceMiniList :ref-id="device.id" area="device" />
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
