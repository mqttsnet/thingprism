<script setup lang="ts">
import { computed, ref } from 'vue'

import { useVendors, type Provider } from '@/features/accounts/vendors'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { openExternal } from '@/shared/lib/openExternal'
import { askText, choose } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDeviceApi, type Device } from '../api'
import { splitCliTools, type AvailableCliRow, type InstalledCliRow } from '../cliTools'
import CliSwitchSheet from './CliSwitchSheet.vue'

/** CC-Switch style CLI manager: detected version, path, active endpoint, switch/revert, upgrade & install. */
const props = defineProps<{
  device: Device
  editable: boolean
  /** Render as a standalone page panel rather than a drawer section. */
  panel?: boolean
}>()

const api = useDeviceApi()
const { providers, providerIcon } = useVendors()

const busyKey = ref<string | null>(null)
const lastOutput = ref<{ title: string; ok: boolean; text: string } | null>(null)
const switching = ref<{ provider: Provider; activeModel: string | null } | null>(null)
const switchOpen = computed({
  get: () => switching.value !== null,
  set: (v) => {
    if (!v) switching.value = null
  },
})

const ready = computed(() => props.editable && props.device.online && !props.device.container)
const groups = computed(() => splitCliTools(props.device, providers.value))

function endpointLabel(url: string | null): string {
  if (!url) return ''
  try {
    const parsed = new URL(url)
    if (parsed.hostname === '127.0.0.1' || parsed.hostname === 'localhost') {
      return t('devices.cli.localGatewayBadge', { port: parsed.port || '80' })
    }
    return parsed.host
  } catch {
    return url
  }
}

async function copy(text: string) {
  if (await copyText(text)) toastDone(t('devices.cli.copied'))
}

async function locate(row: InstalledCliRow) {
  const found = await attempt(api.toolCandidates(props.device.id, row.provider.id, 'cli'), t('common.failed'))
  if (!found) return
  const OTHER = ''
  const picked = await choose({
    title: t('windows.toolWhere', { tool: row.provider.name }),
    description: row.path || t('devices.notFound'),
    options: [
      ...found.value.map((path) => ({ value: path, label: path, icon: 'file', chosen: path === row.path })),
      { value: OTHER, label: t('windows.toolOther'), icon: 'edit' },
    ],
  })
  if (picked === null) return
  const path = picked || (await askText({ title: t('windows.toolPath'), value: row.path ?? '', placeholder: t('windows.toolPathExample') }))
  if (!path) return
  if (await attempt(api.setToolPath(props.device.id, row.provider.id, 'cli', path), t('common.failed'))) {
    toastDone(t('windows.toolSet'))
  }
}

async function upgrade(row: InstalledCliRow) {
  busyKey.value = `upgrade:${row.provider.id}`
  lastOutput.value = null
  try {
    const res = await attempt(api.upgradeTool(props.device.id, row.provider.id), t('common.failed'))
    if (!res) return
    const { ok, output, tool, reason } = res.value
    if (ok) {
      toastDone(t('devices.cli.upgraded', { tool: row.provider.name, version: tool?.version ?? '' }).trim())
    } else {
      toastError(reasonText(reason) || t('common.failed'))
    }
    if (output) lastOutput.value = { title: `${row.provider.name} · ${t('devices.cli.upgrade')}`, ok, text: output }
  } finally {
    busyKey.value = null
  }
}

async function install(row: AvailableCliRow) {
  busyKey.value = `install:${row.provider.id}`
  lastOutput.value = null
  try {
    const res = await attempt(api.installTool(props.device.id, row.provider.id), t('common.failed'))
    if (!res) return
    const { ok, output, tool, reason } = res.value
    if (ok) {
      toastDone(t('devices.cli.installedOk', { tool: row.provider.name, version: tool?.version ?? '' }).trim())
    } else {
      toastError(reasonText(reason) || t('common.failed'))
    }
    if (output) lastOutput.value = { title: `${row.provider.name} · ${t('devices.cli.install')}`, ok, text: output }
  } finally {
    busyKey.value = null
  }
}

async function revert(row: InstalledCliRow) {
  busyKey.value = `revert:${row.provider.id}`
  try {
    const res = await attempt(api.revertToolAccount(props.device.id, row.provider.id), t('common.failed'))
    if (res) toastDone(t('devices.cli.reverted', { tool: row.provider.name }))
  } finally {
    busyKey.value = null
  }
}
</script>

<template>
  <component :is="panel ? 'section' : DrawerSection" :class="{ panel }" :title="panel ? undefined : t('devices.cli.title')">
    <header v-if="panel" class="panel-head">
      <div>
        <h2 class="panel-title">{{ t('devices.cli.localTitle', { name: device.name }) }}</h2>
        <p class="tp-sub">{{ t('devices.cli.localHint') }}</p>
      </div>
      <span class="tp-tag">{{ t('devices.cli.summary', { installed: groups.installed.length, total: groups.installed.length + groups.available.length }) }}</span>
    </header>

    <div v-if="groups.installed.length" class="group">
      <h3 v-if="panel || groups.available.length" class="subhead">{{ t('devices.cli.installedGroup', { count: groups.installed.length }) }}</h3>
      <ul class="tool-list" :class="{ grid: panel }">
        <li v-for="row in groups.installed" :key="row.provider.id" class="tool-card">
          <div class="tool-top">
            <Icon :name="providerIcon(row.provider.id) ?? 'run'" :size="18" />
            <b class="tp-strong tp-ellipsis">{{ row.provider.name }}</b>
            <span v-if="row.version" class="tp-tag ver">v{{ row.version }}</span>
            <span class="tp-spacer" />
            <IconButton v-if="ready" icon="edit" :label="t('devices.cli.changePath')" @click="locate(row)" />
          </div>
          <div v-if="row.activeBaseUrl || row.activeModel" class="active-row" :title="[row.activeBaseUrl, row.activeConfigPath].filter(Boolean).join('\n')">
            <StatusDot tone="ok" />
            <span class="tp-ellipsis">
              {{ t('devices.cli.activeEndpoint', { target: endpointLabel(row.activeBaseUrl) || t('devices.cli.customActive') }) }}
              <template v-if="row.activeModel"> · {{ row.activeModel }}</template>
            </span>
          </div>
          <div class="path-row">
            <code class="path" :title="row.path ?? ''">{{ row.path || t('devices.notFound') }}</code>
            <IconButton v-if="row.path" icon="copy" :label="t('common.copy')" @click="copy(row.path)" />
          </div>
          <div v-if="ready && (row.canSwitch || row.upgradeCmd || row.homepage)" class="actions">
            <UiButton
              v-if="row.canSwitch"
              size="s"
              kind="primary"
              icon="swap"
              :disabled="!!busyKey"
              @click="switching = { provider: row.provider, activeModel: row.activeModel }"
            >
              {{ t('devices.cli.switchAccount') }}
            </UiButton>
            <UiButton
              v-if="row.canSwitch && (row.activeManaged || row.activeBaseUrl)"
              size="s"
              icon="turn"
              :loading="busyKey === `revert:${row.provider.id}`"
              :disabled="!!busyKey"
              @click="revert(row)"
            >
              {{ t('devices.cli.revert') }}
            </UiButton>
            <UiButton
              v-if="row.upgradeCmd"
              size="s"
              icon="up"
              :loading="busyKey === `upgrade:${row.provider.id}`"
              :disabled="!!busyKey"
              @click="upgrade(row)"
            >
              {{ t('devices.cli.upgrade') }}
            </UiButton>
            <UiButton v-else-if="row.homepage" size="s" kind="link" icon="open" @click="openExternal(row.homepage)">
              {{ t('devices.cli.docs') }}
            </UiButton>
          </div>
        </li>
      </ul>
    </div>

    <div v-if="groups.available.length" class="group">
      <h3 class="subhead">{{ t('devices.cli.availableGroup', { count: groups.available.length }) }}</h3>
      <ul class="tool-list" :class="{ grid: panel }">
        <li v-for="row in groups.available" :key="row.provider.id" class="tool-card muted">
          <div class="tool-top">
            <Icon :name="providerIcon(row.provider.id) ?? 'run'" :size="18" />
            <b class="tp-strong tp-ellipsis">{{ row.provider.name }}</b>
            <span class="tp-tag">{{ t('devices.cli.notInstalled') }}</span>
          </div>
          <div v-if="row.installCmd" class="path-row">
            <code class="path" :title="row.installCmd">{{ row.installCmd }}</code>
            <IconButton icon="copy" :label="t('common.copy')" @click="copy(row.installCmd)" />
          </div>
          <div class="actions">
            <UiButton
              v-if="ready && row.installCmd"
              size="s"
              kind="primary"
              icon="down2"
              :loading="busyKey === `install:${row.provider.id}`"
              :disabled="!!busyKey"
              @click="install(row)"
            >
              {{ t('devices.cli.install') }}
            </UiButton>
            <UiButton v-if="row.homepage" size="s" kind="link" icon="open" @click="openExternal(row.homepage)">
              {{ t('devices.cli.officialSite') }}
            </UiButton>
          </div>
        </li>
      </ul>
    </div>

    <div v-if="lastOutput" class="output" :class="{ bad: !lastOutput.ok }">
      <div class="output-head">
        <span class="tp-strong">{{ lastOutput.title }}</span>
        <IconButton icon="x" :label="t('common.close')" @click="lastOutput = null" />
      </div>
      <pre>{{ lastOutput.text }}</pre>
    </div>

    <CliSwitchSheet
      v-model:open="switchOpen"
      :device="device"
      :provider="switching?.provider ?? null"
      :active-model="switching?.activeModel ?? null"
    />
  </component>
</template>

<style scoped>
.panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 16px;
  padding: 16px 18px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.panel-title {
  margin: 0 0 3px;
  font-size: 15px;
  font-weight: 600;
}

.group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.group + .group {
  margin-top: 12px;
}

.subhead {
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--tp-text-muted);
}

.tool-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.tool-list.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(286px, 100%), 1fr));
  gap: 10px;
}

.tool-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 11px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

.tool-card.muted {
  background: var(--tp-soft);
}

.tool-top {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.ver {
  flex: none;
  font-family: var(--tp-mono);
  font-size: 11.5px;
}

.active-row {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 4px 8px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--tp-success) 10%, var(--tp-surface));
  font-size: 12px;
  color: var(--tp-text);
}

.path-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 8px;
  border-radius: 6px;
  background: var(--tp-soft);
}

.tool-card.muted .path-row {
  background: var(--tp-surface);
}

.path {
  flex: 1;
  min-width: 0;
  font-family: var(--tp-mono);
  font-size: 11.5px;
  color: var(--tp-text-muted);
  word-break: break-all;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.output {
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.output.bad {
  border-color: var(--tp-warning);
}

.output-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
  font-size: 12.5px;
}

.output pre {
  margin: 0;
  max-height: 160px;
  overflow: auto;
  font-family: var(--tp-mono);
  font-size: 11.5px;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--tp-text-muted);
}
</style>
