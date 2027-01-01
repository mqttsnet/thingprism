<script setup lang="ts">
import { computed, ref } from 'vue'

import type { Device } from '@/features/devices/api'
import { useProxies } from '@/features/proxies/api'
import { t } from '@/shared/i18n/text'
import SelectField from '@/shared/ui/SelectField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { WindowFields } from '../windowFields'

/** 更多选项: what most windows never need. */
const props = defineProps<{
  editing: boolean
  computers: readonly Device[]
  computer?: Device
  /** It works with an API key or the gateway: there is no account that could be kept apart. */
  service?: boolean
}>()
const fields = defineModel<WindowFields>({ required: true })
const proxies = useProxies()
const open = ref(false)

const terminals = computed(() => (fields.value.openMode === 'cli' ? (props.computer?.terminals ?? []) : []))
</script>

<template>
  <UiButton kind="link" :icon="open ? 'down' : 'next'" :aria-expanded="open" class="more" @click="open = !open">{{ t('windows.more') }}</UiButton>
  <template v-if="open">
    <SelectField
      v-if="!editing && computers.length > 1"
      v-model="fields.deviceId"
      :label="t('windows.column.device')"
      :options="computers.map((d, i) => ({ value: i === 0 ? '' : d.id, label: d.name }))"
    />
    <SelectField
      v-if="terminals.length > 1"
      v-model="fields.terminal"
      :label="t('windows.terminal')"
      :options="[{ value: '', label: t('common.default') }, ...terminals.map((x) => ({ value: x.id, label: x.name }))]"
    />
    <SelectField
      v-model="fields.proxyId"
      :label="t('accounts.drawer.proxy')"
      :options="[{ value: '', label: t('windows.accountProxy') }, ...(proxies.data.value ?? []).map((p) => ({ value: p.id, label: p.name }))]"
    />
    <TextField v-model="fields.args" :label="t('windows.args')" :placeholder="t('windows.argsExample')" autocomplete="off" mono />
    <SettingRow v-if="fields.space !== 'original' && !service" :title="t('windows.share')" :description="t('windows.shareHint')" dense>
      <UiSwitch v-model="fields.share" :label="t('windows.share')" />
    </SettingRow>
  </template>
</template>

<style scoped>
.more {
  margin-top: 12px;
}
</style>
