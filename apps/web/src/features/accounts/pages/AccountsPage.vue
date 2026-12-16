<script setup lang="ts">
import { IconDownload, IconLayoutGrid, IconList, IconPlus, IconSearch, IconTableImport } from '@tabler/icons-vue'
import { NAlert, NButton, NCard, NEmpty, NInput, NRadioButton, NRadioGroup, NSelect, NSpin, useDialog, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { channelInfo, disconnect, startConnect, useConnections, useOfficialApps, useRefreshConnections } from '@/features/channels/api'
import PasswordConnectDialog from '@/features/channels/components/PasswordConnectDialog.vue'
import TargetDialog from '@/features/channels/components/TargetDialog.vue'
import PlatformPauses from '@/features/publishing/components/PlatformPauses.vue'
import { platformById, usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'
import { saveFile } from '@/shared/lib/download'
import PageHeader from '@/shared/ui/PageHeader.vue'

import type { AccountEvent } from '../accountActions'
import { accountsCsv, exportFileName } from '../accountExport'
import { filterFromQuery, filterToQuery, isFiltered, matches, NO_FILTER, STATES, type AccountFilter } from '../accountFilters'
import {
  confirmExit,
  deleteAccount,
  pauseAccount,
  resumeAccount,
  startSession,
  updateAccount,
  useAccounts,
  useRefreshAccounts,
  useRunners,
  type Account,
  type BrowserSession,
} from '../api'
import AccountCard from '../components/AccountCard.vue'
import AccountDialog from '../components/AccountDialog.vue'
import AccountDrawer from '../components/AccountDrawer.vue'
import AccountImportDialog from '../components/AccountImportDialog.vue'
import AccountTable from '../components/AccountTable.vue'
import BatchBar from '../components/BatchBar.vue'
import BrowserViewer from '../components/BrowserViewer.vue'
import EnvironmentDialog from '../components/EnvironmentDialog.vue'
import GrantsDialog from '../components/GrantsDialog.vue'
import { useLoginCheck } from '../useLoginCheck'

/** Platform accounts: log in, see whether each can publish now, and fix what stops it. */
const { workspaceId, workspace, can, isAdmin } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const refresh = useRefreshAccounts()

const platforms = usePlatforms(workspaceId)
const accounts = useAccounts(workspaceId)
const runners = useRunners(workspaceId, () => can('operator'))
const canOperate = computed(() => can('operator'))
const items = computed(() => accounts.data.value ?? [])
const offline = computed(() => runners.isSuccess.value && !(runners.data.value ?? []).some((r) => r.online))
const browserAccounts = computed(() => items.value.some((a) => !a.official))

// Accounts published through official APIs: their authorization and the platform's developer app.
const anyOfficial = computed(() => items.value.some((a) => a.official))
const connections = useConnections(workspaceId, anyOfficial)
// Which platforms take an app password instead of the platform's page: needed when one is added.
const officialApps = useOfficialApps(workspaceId)
const refreshConnections = useRefreshConnections()
function channel(a: Account) {
  if (!a.official) return null
  return channelInfo(
    connections.data.value?.find((c) => c.account_id === a.id),
    officialApps.data.value?.find((app) => app.platform === a.platform),
  )
}
const passwordFor = ref<Account | null>(null)
const targetFor = ref<Account | null>(null)
const passwordApp = computed(() => officialApps.data.value?.find((app) => app.platform === passwordFor.value?.platform))

const route = useRoute()
const router = useRouter()

const checked = ref<string[]>([])

// Filters live in the URL, so a filtered list can be shared, reloaded or linked to (the command palette does).
const filter = ref<AccountFilter>(filterFromQuery(route.query))
watch(
  () => route.query,
  (query) => {
    const next = filterFromQuery(query)
    if (JSON.stringify(next) !== JSON.stringify(filter.value)) filter.value = next
  },
)
watch(
  filter,
  (f) => {
    checked.value = []
    void router.replace({ query: filterToQuery(f, route.query) })
  },
  { deep: true },
)
const shown = computed(() => items.value.filter((a) => matches(a, filter.value)))
const filtered = computed(() => isFiltered(filter.value))
const clearFilter = () => (filter.value = { ...NO_FILTER })

const platformOptions = computed(() => (platforms.data.value ?? []).map((p) => ({ label: p.name, value: p.id })))
const stateOptions = STATES.map((s) => ({ label: s.label, value: s.value }))
const allTags = computed(() => [...new Set(items.value.flatMap((a) => a.tags))].sort((x, y) => x.localeCompare(y, 'zh-CN')))
const tagOptions = computed(() => allTags.value.map((t) => ({ label: t, value: t })))
const ownerOptions = computed(() => {
  const owners = new Map(items.value.filter((a) => a.owner_id).map((a) => [a.owner_id!, a.owner_name ?? '成员']))
  return [{ label: '没有负责人', value: 'none' }, ...[...owners].map(([value, label]) => ({ label, value }))]
})
const runnerOptions = computed(() => {
  const runners = new Map(items.value.filter((a) => a.environment.runner_id).map((a) => [a.environment.runner_id!, a.environment.runner_name ?? '节点']))
  return [...runners].map(([value, label]) => ({ label, value }))
})

// Cards suit a few accounts; the list suits many and is where several can be selected.
const VIEW_KEY = 'tp.accounts.view'
const view = ref<'cards' | 'list'>(localStorage.getItem(VIEW_KEY) === 'list' ? 'list' : 'cards')
watch(view, (v) => {
  localStorage.setItem(VIEW_KEY, v)
  checked.value = []
})
const selected = computed(() => items.value.filter((a) => checked.value.includes(a.id)))
async function batchDone() {
  checked.value = []
  await refresh()
}
const adding = ref(false)
const importing = ref(false)
// 新建 → 平台账号 and the setup step link here with ?add=1; the command palette's 批量添加 with ?import=1.
watch(
  () => [route.query.add, route.query.import],
  ([add, bulk]) => {
    if (add !== '1' && bulk !== '1') return
    if (isAdmin.value) (add === '1' ? adding : importing).value = true
    void router.replace({ query: { ...route.query, add: undefined, import: undefined } })
  },
  { immediate: true },
)

/** After 批量添加: the list of accounts still to log in. */
function showLoggedOut() {
  view.value = 'list'
  filter.value = { ...NO_FILTER, state: 'logged_out' }
}

/** The accounts as a CSV file for a spreadsheet: the ones shown, or the ones selected. */
function exportAccounts(list: Account[]) {
  saveFile(exportFileName(), accountsCsv(list, (id) => platformById(platforms.data.value, id)?.name ?? id))
  message.success(`已导出 ${list.length} 个账号`)
}
const editing = ref<Account | null>(null)
const environment = ref<Account | null>(null)
const granting = ref<Account | null>(null)
const viewer = ref<{ sessionId: string; account: Account } | null>(null)
const checkLogin = useLoginCheck(workspaceId, refresh)

// The account drawer follows ?account=<id>, so it can be linked to and survives a reload.
const detailId = ref<string | null>(typeof route.query.account === 'string' ? route.query.account : null)
const detail = computed(() => items.value.find((a) => a.id === detailId.value) ?? null)
watch(
  () => route.query.account,
  (id) => (detailId.value = typeof id === 'string' ? id : null),
)
watch(detailId, (id) => {
  if ((route.query.account ?? null) !== id) void router.replace({ query: { ...route.query, account: id ?? undefined } })
})

function platformOf(a: Account) {
  return platformById(platforms.data.value, a.platform)
}

function badge(a: Account) {
  const p = platformOf(a)
  return { name: p?.name ?? a.platform, short: p?.short ?? '?' }
}

async function run(task: () => Promise<unknown>, done?: string) {
  try {
    await task()
    if (done) message.success(done)
  } catch (error) {
    message.error(errorText(error, '操作失败，请稍后重试'))
  } finally {
    await refresh()
    if (anyOfficial.value) await refreshConnections()
  }
}

/** Authorize on the platform: an app password here, or its own page (it sends the browser back). */
async function connect(account: Account) {
  const app = officialApps.data.value?.find((a) => a.platform === account.platform)
  if (app?.auth === 'password') {
    passwordFor.value = account
    return
  }
  try {
    window.location.assign(await startConnect(workspaceId.value, account.id))
  } catch (error) {
    message.error(errorText(error, '没有打开授权页面，请稍后重试'))
  }
}

async function connectedHere() {
  const account = passwordFor.value
  passwordFor.value = null
  await refresh()
  await refreshConnections()
  if (account) askForTarget(account.id)
}

/** After authorizing on a platform with pages or boards: choose one when there is a choice. */
function askForTarget(accountId: string) {
  const account = items.value.find((a) => a.id === accountId)
  if (account && channel(account)?.gap) targetFor.value = account
}

function disconnectAccount(account: Account) {
  dialog.warning({
    title: `断开「${account.name}」的授权？`,
    content: '排队的发布会等到重新授权后再开始。平台那边的授权可以在平台的应用设置里一并撤销。',
    positiveText: '断开',
    negativeText: '取消',
    onPositiveClick: () => run(() => disconnect(workspaceId.value, account.id), '已断开授权'),
  })
}

// The platform's authorization page sends the browser back here with ?connected= or ?connect_error=.
watch(
  () => [route.query.connected, route.query.connect_error, accounts.isSuccess.value, connections.isSuccess.value, officialApps.isSuccess.value],
  ([connected, failed]) => {
    if (typeof failed === 'string') {
      message.error(failed, { duration: 8000 })
      void router.replace({ query: { ...route.query, connect_error: undefined } })
      return
    }
    if (typeof connected !== 'string' || !accounts.isSuccess.value || !connections.isSuccess.value || !officialApps.isSuccess.value) return
    void router.replace({ query: { ...route.query, connected: undefined } })
    const account = items.value.find((a) => a.id === connected)
    if (account) message.success(`「${account.name}」已授权，可以发布了`)
    askForTarget(connected)
  },
  { immediate: true },
)

async function open(account: Account, kind: 'login' | 'takeover') {
  try {
    const session = await startSession(workspaceId.value, account.id, kind)
    viewer.value = { sessionId: session.id, account }
  } catch (error) {
    message.error(errorText(error, '浏览器没有打开'))
  }
  await refresh()
}

async function viewerClosed(session: BrowserSession | null) {
  const account = viewer.value?.account
  viewer.value = null
  await refresh()
  if (session?.logged_in && account) message.success(`「${account.name}」已登录，可以发布了`)
}

/** A new account: log in (or authorize) right away when it can. */
async function added(account: Account) {
  await refresh()
  if (account.official) await connect(account)
  else if (account.environment.runner_online && account.can_use) await open(account, 'login')
  else message.info(`已添加「${account.name}」。执行节点在线后点「登录」。`)
}

function pause(account: Account) {
  void run(() => pauseAccount(workspaceId.value, account.id), `已暂停「${account.name}」的发布队列`)
}

function remove(account: Account) {
  dialog.warning({
    title: `删除「${account.name}」？`,
    content: '它排队和定时的发布会取消，执行节点上的浏览器资料（登录状态）也会删除。发布记录会保留。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => run(() => deleteAccount(workspaceId.value, account.id), '账号已删除'),
  })
}

function toggleDisabled(account: Account) {
  const disabled = account.status !== 'disabled'
  void run(() => updateAccount(workspaceId.value, account.id, { disabled }), disabled ? '账号已停用' : '账号已启用')
}

function onEvent(account: Account, event: AccountEvent) {
  switch (event) {
    case 'details':
      detailId.value = account.id
      return
    case 'check':
      return checkLogin(account)
    case 'login':
    case 'takeover':
      return open(account, event)
    case 'pause':
      return pause(account)
    case 'resume':
      return run(() => resumeAccount(workspaceId.value, account.id), '已恢复，排队的发布会继续')
    case 'confirmExit':
      return run(() => confirmExit(workspaceId.value, account.id), '已记下新的出口')
    case 'edit':
      editing.value = account
      return
    case 'environment':
      environment.value = account
      return
    case 'grants':
      granting.value = account
      return
    case 'toggleDisabled':
      return toggleDisabled(account)
    case 'remove':
      return remove(account)
    case 'connect':
      return connect(account)
    case 'target':
      targetFor.value = account
      return
    case 'disconnect':
      return disconnectAccount(account)
  }
}
</script>

<template>
  <PageHeader
    title="平台账号"
    :trail="[workspace?.name ?? '', '账号与环境']"
    description="国内平台的账号各有自己的浏览器：登录状态、代理和执行节点分开保存；海外平台的账号授权后通过官方接口发布。同一个账号同一时间只做一件事。"
  >
    <template #actions>
      <NButton v-if="isAdmin" secondary data-testid="import-accounts" @click="importing = true">
        <template #icon><IconTableImport :size="16" /></template>
        批量添加
      </NButton>
      <NButton v-if="isAdmin" type="primary" data-testid="add-account" @click="adding = true">
        <template #icon><IconPlus :size="16" /></template>
        添加账号
      </NButton>
    </template>
  </PageHeader>

  <NAlert v-if="offline && canOperate && browserAccounts" type="warning" class="notice" title="没有在线的执行节点">
    账号的浏览器运行在执行节点上，节点离线时不能登录和发布。「本机」节点随服务启动；其他节点要在那台电脑上运行起来。
    <RouterLink :to="{ name: 'runners', params: { workspaceId } }">查看执行节点</RouterLink>
  </NAlert>
  <PlatformPauses />

  <NCard size="small" class="filters">
    <div class="filter-row">
      <NInput v-model:value="filter.q" clearable size="small" placeholder="搜索名称、平台 ID、备注或标签" class="search" data-testid="account-search">
        <template #prefix><IconSearch :size="14" /></template>
      </NInput>
      <NSelect
        filterable
        :value="filter.platform || null"
        :options="platformOptions"
        clearable
        size="small"
        placeholder="全部平台"
        class="pick"
        @update:value="(v: string | null) => (filter.platform = v ?? '')"
      />
      <NSelect
        :value="filter.state || null"
        :options="stateOptions"
        clearable
        size="small"
        placeholder="全部状态"
        class="pick"
        data-testid="account-state-filter"
        @update:value="(v: string | null) => (filter.state = v ?? '')"
      />
      <NSelect
        v-if="tagOptions.length"
        :value="filter.tag || null"
        :options="tagOptions"
        clearable
        filterable
        size="small"
        placeholder="标签"
        class="pick"
        data-testid="account-tag-filter"
        @update:value="(v: string | null) => (filter.tag = v ?? '')"
      />
      <NSelect
        filterable
        :value="filter.owner || null"
        :options="ownerOptions"
        clearable
        size="small"
        placeholder="负责人"
        class="pick"
        @update:value="(v: string | null) => (filter.owner = v ?? '')"
      />
      <NSelect
        v-if="runnerOptions.length > 1"
        filterable
        :value="filter.runner || null"
        :options="runnerOptions"
        clearable
        size="small"
        placeholder="执行节点"
        class="pick"
        @update:value="(v: string | null) => (filter.runner = v ?? '')"
      />
      <span class="count tp-muted">{{ filtered ? `${shown.length} / ${items.length} 个` : `共 ${items.length} 个` }}</span>
      <NButton v-if="filtered" text size="small" type="primary" @click="clearFilter">清除筛选</NButton>
      <NButton size="small" quaternary :disabled="!shown.length" data-testid="export-accounts" @click="exportAccounts(shown)">
        <template #icon><IconDownload :size="14" /></template>
        导出
      </NButton>
      <NRadioGroup v-model:value="view" size="small" class="view" aria-label="显示方式">
        <NRadioButton value="cards" data-testid="view-cards"><IconLayoutGrid :size="14" class="icon" />卡片</NRadioButton>
        <NRadioButton value="list" data-testid="view-list"><IconList :size="14" class="icon" />列表</NRadioButton>
      </NRadioGroup>
    </div>
  </NCard>

  <NSpin :show="accounts.isPending.value">
    <NEmpty v-if="accounts.isSuccess.value && !items.length" description="还没有平台账号" class="empty">
      <template #extra>
        <ol class="steps tp-muted">
          <li>添加账号，选择平台；国内平台再选运行浏览器的执行节点</li>
          <li>国内平台点「登录」，在弹出的浏览器画面里扫码或输入验证码；海外平台点「授权」</li>
          <li>在平台稿里点「发布」，选择这个账号</li>
        </ol>
        <NButton v-if="isAdmin" secondary @click="adding = true">添加账号</NButton>
      </template>
    </NEmpty>
    <NEmpty v-else-if="accounts.isSuccess.value && !shown.length" description="没有符合条件的账号" class="empty">
      <template #extra><NButton secondary @click="clearFilter">清除筛选</NButton></template>
    </NEmpty>
    <template v-else-if="view === 'list'">
      <NCard size="small" content-style="padding: 0">
        <AccountTable
          v-model:checked="checked"
          :accounts="shown"
          :platform="badge"
          :channel="channel"
          :is-admin="isAdmin"
          :can-operate="canOperate"
          @act="onEvent"
        />
      </NCard>
      <BatchBar
        v-if="selected.length"
        :workspace-id="workspaceId"
        :selected="selected"
        :all-tags="allTags"
        :is-admin="isAdmin"
        @done="batchDone"
        @clear="checked = []"
        @export="exportAccounts(selected)"
      />
    </template>
    <div v-else class="grid">
      <AccountCard
        v-for="a in shown"
        :key="a.id"
        :account="a"
        :platform-name="badge(a).name"
        :platform-short="badge(a).short"
        :channel="channel(a)"
        :is-admin="isAdmin"
        :can-operate="canOperate"
        @details="onEvent(a, 'details')"
        @check="onEvent(a, 'check')"
        @login="onEvent(a, 'login')"
        @takeover="onEvent(a, 'takeover')"
        @pause="onEvent(a, 'pause')"
        @resume="onEvent(a, 'resume')"
        @confirm-exit="onEvent(a, 'confirmExit')"
        @edit="onEvent(a, 'edit')"
        @environment="onEvent(a, 'environment')"
        @grants="onEvent(a, 'grants')"
        @toggle-disabled="onEvent(a, 'toggleDisabled')"
        @remove="onEvent(a, 'remove')"
        @connect="onEvent(a, 'connect')"
        @target="onEvent(a, 'target')"
        @disconnect="onEvent(a, 'disconnect')"
      />
    </div>
  </NSpin>

  <AccountImportDialog
    :show="importing"
    :workspace-id="workspaceId"
    :existing="items"
    @update:show="importing = $event"
    @changed="refresh()"
    @login="showLoggedOut"
  />
  <AccountDialog :show="adding" :workspace-id="workspaceId" :is-admin="isAdmin" @update:show="adding = $event" @saved="added" />
  <AccountDialog
    :show="!!editing"
    :workspace-id="workspaceId"
    :account="editing"
    :is-admin="isAdmin"
    @update:show="!$event && (editing = null)"
    @saved="refresh()"
  />
  <AccountDrawer
    :workspace-id="workspaceId"
    :account="detail"
    :platform="detail ? badge(detail) : null"
    :channel="detail ? channel(detail) : null"
    :is-admin="isAdmin"
    :can-operate="canOperate"
    @close="detailId = null"
    @act="onEvent"
  />
  <EnvironmentDialog :workspace-id="workspaceId" :account="environment" @close="environment = null" @saved="(environment = null), refresh()" />
  <PasswordConnectDialog
    :workspace-id="workspaceId"
    :account="passwordFor"
    :platform-name="passwordApp?.name ?? ''"
    :console-url="passwordApp?.console ?? ''"
    @close="passwordFor = null"
    @connected="connectedHere"
  />
  <TargetDialog
    :workspace-id="workspaceId"
    :account="targetFor"
    :channel="targetFor ? channel(targetFor) : null"
    @close="targetFor = null"
    @saved="(targetFor = null), run(async () => undefined)"
  />
  <GrantsDialog :workspace-id="workspaceId" :account="granting" @close="granting = null" @saved="(granting = null), refresh()" />
  <BrowserViewer
    :workspace-id="workspaceId"
    :session-id="viewer?.sessionId ?? null"
    :account-name="viewer?.account.name ?? ''"
    @closed="viewerClosed"
  />
</template>

<style scoped>
.notice,
.filters {
  margin-bottom: 16px;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.search {
  width: 240px;
}

.pick {
  width: 130px;
}

.count {
  margin-left: auto;
  font-size: 12px;
  white-space: nowrap;
}

.view .icon {
  margin-right: 4px;
  vertical-align: -2px;
}

.empty {
  margin-top: 48px;
}

.steps {
  max-width: 420px;
  margin: 0 auto 12px;
  padding-left: 20px;
  text-align: left;
  font-size: 13px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
</style>
