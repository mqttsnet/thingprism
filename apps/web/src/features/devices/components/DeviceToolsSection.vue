<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { activeClientEntry, clientEntriesFor, type ClientAuthEntry } from '@/features/accounts/clientAuth'
import ClientAuthSwitchSheet from '@/features/accounts/components/ClientAuthSwitchSheet.vue'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useAccountRights } from '@/features/accounts/useAccountRights'
import { modeText, useVendors, type Provider } from '@/features/accounts/vendors'
import { useInstances } from '@/features/instances/api'
import { isLive } from '@/features/instances/state'
import { attempt, traceLog } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { openExternal } from '@/shared/lib/openExternal'
import { askText, choose } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import { toastDone, toastError, toastInfo } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDeviceApi, type Device } from '../api'
import { endedSince, overtaken, splitCliTools, type InstalledCliRow, type ToolPackage } from '../cliTools'
import CliSwitchSheet from './CliSwitchSheet.vue'
import PackageFailure from './PackageFailure.vue'

/** The tools of a computer: version, path, which sign-in or key they use, installing and upgrading them. */
const props = defineProps<{
  device: Device
  editable: boolean
}>()

const api = useDeviceApi()
const accounts = useAccounts()
const instances = useInstances()
const signIn = useSignInFlow()
const rights = useAccountRights()
const { providers, providerIcon } = useVendors()

const busyKey = ref<string | null>(null)
const switching = ref<{ provider: Provider; activeModel: string | null; activeSmallModel: string | null } | null>(null)
const switchOpen = computed({
  get: () => switching.value !== null,
  set: (v) => {
    if (!v) switching.value = null
  },
})
const authProvider = ref<Provider | null>(null)
const authOpen = computed({
  get: () => authProvider.value !== null,
  set: (v) => {
    if (!v) authProvider.value = null
  },
})

const ready = computed(() => props.editable && props.device.online && !props.device.container)
const groups = computed(() => splitCliTools(props.device, providers.value))

/** Installing goes on when nobody looks, so all of it is told by the server: what is being done and how it ended. */
function packageOf(provider: string, action: ToolPackage['action'], state: ToolPackage['state']) {
  return props.device.packages.find((p) => p.provider === provider && p.action === action && p.state === state)
}
const isRunning = (provider: string, action: ToolPackage['action']) => !!packageOf(provider, action, 'running')
const failure = (provider: string, action: ToolPackage['action']) => packageOf(provider, action, 'failed')
function notUpgraded(row: InstalledCliRow): ToolPackage | undefined {
  const failed = failure(row.provider.id, 'upgrade')
  return failed && overtaken(failed, row.cli?.version ?? null) ? undefined : failed
}
/** One after the other: installers of the same kind get in each other's way. */
const installing = computed(() => props.device.packages.some((p) => p.state === 'running'))

const unfolded = ref<boolean | null>(null)
/** Folded, unless something in it is going on or went wrong. */
const availableOpen = computed(() => unfolded.value ?? groups.value.available.some((row) => isRunning(row.provider.id, 'install') || failure(row.provider.id, 'install')))

watch(
  () => [props.device.id, props.device.packages] as const,
  ([id, now], [before, then]) => {
    if (id !== before) return
    for (const ended of endedSince(then, now)) sayEnded(ended)
  },
)

function sayEnded(ended: ToolPackage) {
  const tool = providers.value.find((p) => p.id === ended.provider)?.name ?? ended.provider
  if (ended.state === 'done' && ended.reason) {
    toastInfo(reasonText(ended.reason))
    return
  }
  if (ended.state === 'done') {
    toastDone(t(ended.action === 'install' ? 'devices.cli.installedOk' : 'devices.cli.upgraded', { tool, version: ended.version ?? '' }).trim())
    return
  }
  const run = traceLog(ended.trace_id)
  toastError(reasonText(ended.reason) || t('common.failed'), run && { label: t('common.viewLog'), run })
}

interface AuthMeta {
  entries: ClientAuthEntry[]
  active: ClientAuthEntry | null
  liveCount: number
  needsLogin: boolean
}

const authByProvider = computed(() => {
  const map = new Map<string, AuthMeta>()
  const allAccounts = accounts.data.value ?? []
  const live = (instances.data.value ?? []).filter((w) => w.device_id === props.device.id && isLive(w))
  for (const provider of providers.value) {
    if (provider.kind !== 'tool') continue
    const entries = clientEntriesFor(provider.id, allAccounts)
    map.set(provider.id, {
      entries,
      active: activeClientEntry(entries),
      liveCount: live.filter((w) => w.provider === provider.id).length,
      needsLogin: entries.some((e) => e.needsLogin),
    })
  }
  return map
})

function authOf(providerId: string): AuthMeta {
  return authByProvider.value.get(providerId) ?? { entries: [], active: null, liveCount: 0, needsLogin: false }
}

function addAuthorized(provider: Provider) {
  signIn.open({ kind: 'add', vendorId: provider.vendor_id, use: 'work' })
}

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

async function begin(provider: Provider, action: ToolPackage['action']) {
  busyKey.value = `${action}:${provider.id}`
  const { installTool, upgradeTool } = api
  await attempt((action === 'install' ? installTool : upgradeTool)(props.device.id, provider.id), t('common.failed'))
  busyKey.value = null
}

function upgradeText(row: InstalledCliRow): string {
  if (isRunning(row.provider.id, 'upgrade')) return t('devices.cli.upgrading')
  return row.newerVersion ? t('devices.cli.upgradeTo', { version: row.newerVersion }) : t('devices.cli.upgrade')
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
  <DrawerSection :title="t('devices.cli.title')">
    <div v-if="groups.installed.length" class="group">
      <h3 v-if="groups.available.length" class="subhead">{{ t('devices.cli.installedGroup', { count: groups.installed.length }) }}</h3>
      <ul class="tool-list">
        <li v-for="row in groups.installed" :key="row.provider.id" class="tool-card">
          <div class="tool-top">
            <Icon :name="providerIcon(row.provider.id) ?? 'run'" :size="18" />
            <b class="tp-strong tp-ellipsis">{{ row.provider.name }}</b>
            <span v-if="row.version" class="tp-tag ver">v{{ row.version }}</span>
            <span v-if="row.newerVersion" class="tp-tag newer">{{ t('devices.cli.newer', { version: row.newerVersion }) }}</span>
            <span class="tp-spacer" />
            <IconButton v-if="ready" icon="edit" :label="t('devices.cli.changePath')" @click="locate(row)" />
          </div>
          <div v-if="authOf(row.provider.id).entries.length" class="auth-row">
            <StatusDot :tone="authOf(row.provider.id).needsLogin ? 'warn' : authOf(row.provider.id).liveCount ? 'busy' : 'ok'" />
            <span class="tp-ellipsis">
              {{ t('devices.cli.authCurrent', { name: authOf(row.provider.id).active?.account.name ?? '—' }) }}
              <template v-if="authOf(row.provider.id).active?.remainingPercent !== null && authOf(row.provider.id).active?.remainingPercent !== undefined">
                · {{ authOf(row.provider.id).active?.remainingPercent }}%
              </template>
            </span>
            <span class="tp-spacer" />
            <span v-if="authOf(row.provider.id).liveCount" class="tp-tag live-tag">
              {{ t('devices.cli.authLive', { count: authOf(row.provider.id).liveCount }) }}
            </span>
            <span class="tp-tag">{{ t('devices.cli.authCount', { count: authOf(row.provider.id).entries.length }) }}</span>
          </div>
          <div v-if="row.activeBaseUrl || row.activeModel" class="active-row" :title="[row.activeBaseUrl, row.activeConfigPath].filter(Boolean).join('\n')">
            <StatusDot tone="ok" />
            <span class="tp-ellipsis">
              {{ t('devices.cli.activeEndpoint', { target: endpointLabel(row.activeBaseUrl) || t('devices.cli.customActive') }) }}
              <template v-if="row.activeModel"> · {{ row.activeModel }}</template>
              <template v-if="row.activeSmallModel"> · {{ t('devices.cli.smallIs', { model: row.activeSmallModel }) }}</template>
            </span>
          </div>
          <div class="path-row">
            <code class="path" :title="row.path ?? ''">{{ row.path || t('devices.notFound') }}</code>
            <IconButton v-if="row.path" icon="copy" :label="t('common.copy')" @click="copy(row.path)" />
          </div>
          <p v-if="row.desktop?.path && row.desktop.path !== row.path" class="tp-sub tp-ellipsis app" :title="row.desktop.path">
            {{ modeText(row.provider, 'desktop') }}<template v-if="row.desktop.version"> {{ row.desktop.version }}</template> · {{ row.desktop.path }}
          </p>
          <PackageFailure v-if="notUpgraded(row)" :failed="notUpgraded(row)!" />
          <div v-if="ready || authOf(row.provider.id).entries.length || rights.uses.value" class="actions">
            <UiButton
              v-if="authOf(row.provider.id).entries.length"
              size="s"
              icon="swap"
              :disabled="!!busyKey"
              @click="authProvider = row.provider"
            >
              {{ t('devices.cli.authSwitch') }}
            </UiButton>
            <UiButton
              v-else-if="rights.uses.value"
              size="s"
              icon="plus"
              :disabled="!!busyKey"
              @click="addAuthorized(row.provider)"
            >
              {{ t('devices.cli.authAdd') }}
            </UiButton>
            <UiButton
              v-if="ready && row.canSwitch"
              size="s"
              icon="sliders"
              :disabled="!!busyKey"
              @click="switching = { provider: row.provider, activeModel: row.activeModel, activeSmallModel: row.activeSmallModel }"
            >
              {{ t('devices.cli.apiSwitch') }}
            </UiButton>
            <UiButton
              v-if="ready && row.canSwitch && row.activeManaged"
              size="s"
              icon="turn"
              :loading="busyKey === `revert:${row.provider.id}`"
              :disabled="!!busyKey"
              @click="revert(row)"
            >
              {{ t('devices.cli.revert') }}
            </UiButton>
            <UiButton
              v-if="(row.upgradable && ready) || isRunning(row.provider.id, 'upgrade')"
              size="s"
              icon="up"
              :loading="busyKey === `upgrade:${row.provider.id}` || isRunning(row.provider.id, 'upgrade')"
              :disabled="!!busyKey || installing"
              @click="begin(row.provider, 'upgrade')"
            >
              {{ upgradeText(row) }}
            </UiButton>
            <UiButton v-else-if="row.homepage" size="s" kind="link" icon="open" @click="openExternal(row.homepage)">
              {{ t(row.newerVersion ? 'devices.cli.upgradeThere' : 'devices.cli.docs') }}
            </UiButton>
          </div>
        </li>
      </ul>
    </div>

    <div v-if="groups.available.length" class="group">
      <UiButton kind="link" size="s" :icon="availableOpen ? 'down' : 'next'" :aria-expanded="availableOpen" class="fold" @click="unfolded = !availableOpen">
        {{ t('devices.cli.availableGroup', { count: groups.available.length }) }}
      </UiButton>
      <ul v-if="availableOpen" class="tool-list">
        <li v-for="row in groups.available" :key="row.provider.id" class="tool-card muted">
          <div class="tool-top">
            <Icon :name="providerIcon(row.provider.id) ?? 'run'" :size="18" />
            <b class="tp-strong tp-ellipsis">{{ row.provider.name }}</b>
            <span class="tp-tag">{{ t('devices.cli.notInstalled') }}</span>
          </div>
          <div v-if="authOf(row.provider.id).entries.length" class="auth-row">
            <StatusDot :tone="authOf(row.provider.id).needsLogin ? 'warn' : 'ok'" />
            <span class="tp-ellipsis">
              {{ t('devices.cli.authCurrent', { name: authOf(row.provider.id).active?.account.name ?? '—' }) }}
            </span>
            <span class="tp-spacer" />
            <span class="tp-tag">{{ t('devices.cli.authCount', { count: authOf(row.provider.id).entries.length }) }}</span>
          </div>
          <div v-if="row.installCmd" class="path-row">
            <code class="path" :title="row.installCmd">{{ row.installCmd }}</code>
            <IconButton icon="copy" :label="t('common.copy')" @click="copy(row.installCmd)" />
          </div>
          <PackageFailure v-if="failure(row.provider.id, 'install')" :failed="failure(row.provider.id, 'install')!" />
          <div class="actions">
            <UiButton
              v-if="row.installCmd && (ready || isRunning(row.provider.id, 'install'))"
              size="s"
              icon="down2"
              :loading="busyKey === `install:${row.provider.id}` || isRunning(row.provider.id, 'install')"
              :disabled="!!busyKey || installing"
              @click="begin(row.provider, 'install')"
            >
              {{ t(isRunning(row.provider.id, 'install') ? 'devices.cli.installing' : 'devices.cli.install') }}
            </UiButton>
            <UiButton
              v-if="authOf(row.provider.id).entries.length"
              size="s"
              icon="swap"
              @click="authProvider = row.provider"
            >
              {{ t('devices.cli.authSwitch') }}
            </UiButton>
            <UiButton v-else-if="rights.uses.value" size="s" icon="plus" @click="addAuthorized(row.provider)">
              {{ t('devices.cli.authAdd') }}
            </UiButton>
            <UiButton v-if="row.homepage" size="s" kind="link" icon="open" @click="openExternal(row.homepage)">
              {{ t('devices.cli.officialSite') }}
            </UiButton>
          </div>
        </li>
      </ul>
    </div>

    <CliSwitchSheet
      v-model:open="switchOpen"
      :device="device"
      :provider="switching?.provider ?? null"
      :active-model="switching?.activeModel ?? null"
      :active-small-model="switching?.activeSmallModel ?? null"
    />
    <ClientAuthSwitchSheet v-model:open="authOpen" :provider="authProvider" :device-id="device.id" />
  </DrawerSection>
</template>

<style scoped>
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
  --tp-inset: var(--tp-surface);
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

.newer {
  flex: none;
  background: color-mix(in srgb, var(--tp-secondary) 16%, transparent);
  color: var(--tp-text);
}

.auth-row {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 5px 8px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--tp-secondary) 10%, var(--tp-surface));
  font-size: 12px;
  color: var(--tp-text);
}

.live-tag {
  background: color-mix(in srgb, var(--tp-secondary) 16%, transparent);
  color: var(--tp-secondary);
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

.app {
  margin: 0;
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

.fold {
  align-self: flex-start;
}
</style>
