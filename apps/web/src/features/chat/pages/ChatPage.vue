<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors, vendorName } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import { currentShell } from '@/shared/native/platform'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { covered } from '@/shared/ui/overlays'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import ChatBar from '../components/ChatBar.vue'
import ChatList from '../components/ChatList.vue'
import ChatTabs, { type OpenChatTab } from '../components/ChatTabs.vue'
import EmbeddedStage from '../components/EmbeddedStage.vue'
import WindowStage from '../components/WindowStage.vue'
import { embedded, nextZoom } from '../embedded'
import { chatGroups, chatShortcut, findRow, inOrder, reorderTabIds, type ChatRow } from '../list'
import { useChatChoice, useChatPages } from '../useChat'

/** 对话: every account that can chat in one list, and the official page of the one that is chosen. */
const { allowed } = useWorkspace()
const canAdd = computed(() => allowed('accounts.use'))
const accounts = useAccounts()
const { vendors, providerById } = useVendors()
const pages = useChatPages()
const choice = useChatChoice()
const signIn = useSignInFlow()
const now = useNow()
/** Another page asks for an account: `?id=`. It is opened at once, because that was the button. */
const asked = useQueryParam('id')

const groups = computed(() => chatGroups(accounts.data.value ?? [], vendors.value))
const chatVendors = computed(() => vendors.value.filter((v) => v.chat))
const rows = computed(() => inOrder(groups.value))
const current = computed(() => findRow(rows.value, asked.value) ?? findRow(rows.value, choice.chosen) ?? rows.value[0])
const view = computed(() => current.value && pages.viewOf(current.value.login.account_id))
const provider = computed(() => current.value && providerById.value.get(current.value.login.provider))
const icon = computed(() => groups.value.find((g) => g.rows.some((r) => r === current.value))?.vendor.icon)
const needsLogin = computed(() => current.value?.login.status === 'needs_login')
const open = computed(() => new Set((pages.views.data.value ?? []).filter((v) => v.state === 'open' || v.state === 'cut').map((v) => v.account_id)))

/** Pages inside the app that are in a window of their own right now, by the id of their view. */
const detached = ref<ReadonlySet<string>>(new Set())
const inApp = computed(() => (view.value?.engine === 'embedded' && view.value.state !== 'closed' ? view.value : undefined))
/** Keep EmbeddedStage continuously mounted once any embedded view is alive so switching tabs never tears it down. */
const hasEmbedded = computed(
  () => !!inApp.value || (pages.views.data.value ?? []).some((v) => v.engine === 'embedded' && v.state !== 'closed'),
)
const rowByLoginId = computed(() => new Map(rows.value.map((r) => [r.login.account_id, r])))
const iconByLoginId = computed(() => {
  const map = new Map<string, string>()
  for (const group of groups.value) for (const r of group.rows) map.set(r.login.account_id, group.vendor.icon)
  return map
})
const openTabs = computed<OpenChatTab[]>(() => {
  const live = new Map((pages.views.data.value ?? []).filter((v) => v.state !== 'closed').map((v) => [v.id, v]))
  const orderedIds = [...tabOrder.value.filter((id) => live.has(id)), ...[...live.keys()].filter((id) => !tabOrder.value.includes(id))]
  const tabs: OpenChatTab[] = []
  for (const id of orderedIds) {
    const v = live.get(id)!
    const row = rowByLoginId.value.get(v.account_id)
    if (!row) continue
    tabs.push({ row, view: v, icon: iconByLoginId.value.get(v.account_id) ?? 'chat', detached: detached.value.has(v.id) })
  }
  return tabs
})
/** Stable left-to-right browser tab order so clicking a tab never reorders the strip. */
const tabOrder = ref<string[]>([])
const restoreDismissed = ref(false)
const restoring = ref(false)

watch(
  () => pages.views.data.value,
  (list) => {
    if (!list) return
    const liveIds = new Set(list.filter((v) => v.state !== 'closed').map((v) => v.id))
    const kept = tabOrder.value.filter((id) => liveIds.has(id))
    const added = [...liveIds].filter((id) => !kept.includes(id))
    tabOrder.value = [...kept, ...added]
  },
  { immediate: true },
)

watch(openTabs, (tabs) => {
  if (tabs.length > 0) choice.rememberTabs(tabs.map((tab) => tab.row.login.account_id))
})

const restorableRows = computed(() => {
  if (restoreDismissed.value || openTabs.value.length > 0) return []
  return choice.savedTabs
    .map((id) => rowByLoginId.value.get(id))
    .filter((row): row is ChatRow => !!row && row.login.status !== 'needs_login')
})

async function restoreLastTabs() {
  const list = restorableRows.value
  if (!list.length || restoring.value) return
  restoring.value = true
  restoreDismissed.value = true
  try {
    for (const row of list) {
      await pages.open(row.login.account_id)
    }
    const target = list.find((r) => r.account.id === choice.chosen) ?? list[0]!
    choice.chosen = target.account.id
  } finally {
    restoring.value = false
  }
}

function dismissRestore() {
  restoreDismissed.value = true
  choice.rememberTabs([])
}

async function closeTab(v: NonNullable<typeof view.value>) {
  const wasActive = current.value?.login.account_id === v.account_id
  const remaining = openTabs.value.filter((tab) => tab.view.id !== v.id)
  if (remaining.length === 0) choice.rememberTabs([])
  await pages.close(v)
  if (wasActive && remaining[0]) {
    choice.chosen = remaining[0].row.account.id
    asked.value = null
  }
}

function reorderTabs(fromViewId: string, toViewId: string) {
  tabOrder.value = reorderTabIds(tabOrder.value, fromViewId, toViewId)
}

async function closeOtherTabs(keepViewId: string) {
  const others = openTabs.value.filter((tab) => tab.view.id !== keepViewId)
  if (!others.length) return
  for (const tab of others) {
    await pages.close(tab.view)
  }
  const kept = openTabs.value.find((tab) => tab.view.id === keepViewId)
  if (kept) choice.rememberTabs([kept.row.login.account_id])
}
const isDetached = computed({
  get: () => inApp.value !== undefined && detached.value.has(inApp.value.id),
  set: (is) => {
    const id = inApp.value?.id
    if (id) detached.value = new Set(is ? [...detached.value, id] : [...detached.value].filter((each) => each !== id))
  },
})
async function detach() {
  if (!inApp.value || !current.value) return
  await embedded.detach(inApp.value.id, `${current.value.account.name} · ${inApp.value.title}`)
  isDetached.value = true
}
// Closed here, or by the server: the one that was shown longest ago, or whose account is gone. Its view goes then.
watch(
  () => pages.views.data.value,
  (list) => {
    if (!list) return
    const inside = new Set(list.filter((v) => v.engine === 'embedded' && v.state !== 'closed').map((v) => v.id))
    void embedded.keepOnly(inside)
    detached.value = new Set([...detached.value].filter((id) => inside.has(id)))
  },
)

/** Choosing an account means wanting its page: it opens, or comes to the front. */
function choose(row: ChatRow) {
  choice.chosen = row.account.id
  asked.value = null
  if (row.login.status !== 'needs_login' || pages.viewOf(row.login.account_id)?.state === 'open') void pages.open(row.login.account_id)
}

const stop = watch(
  [asked, rows],
  ([id, list]) => {
    const row = findRow(list, id)
    if (row) choose(row)
  },
  { immediate: true },
)

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
}

function onKeydown(event: KeyboardEvent) {
  if (covered.value) return
  const action = chatShortcut(event, { inDesktop: currentShell() === 'desktop' })
  if (!action) return
  if (action.kind === 'accountIndex') {
    const row = rows.value[action.index]
    if (!row) return
    event.preventDefault()
    choose(row)
    return
  }
  if (action.kind === 'tabDelta') {
    const tabs = openTabs.value
    if (tabs.length < 2) return
    event.preventDefault()
    const currentIdx = tabs.findIndex((tab) => tab.row.login.account_id === current.value?.login.account_id)
    const nextIdx = (currentIdx + action.delta + tabs.length) % tabs.length
    choose(tabs[nextIdx]!.row)
    return
  }
  if (isEditableTarget(event.target)) return
  if (action.kind === 'closeTab') {
    const activeTab = openTabs.value.find((tab) => tab.row.login.account_id === current.value?.login.account_id)
    if (!activeTab) return
    event.preventDefault()
    void closeTab(activeTab.view)
    return
  }
  if (action.kind === 'nav' && inApp.value) {
    event.preventDefault()
    if (action.action === 'back') void embedded.back(inApp.value.id)
    else void embedded.forward(inApp.value.id)
  }
}
onMounted(() => globalThis.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  globalThis.removeEventListener('keydown', onKeydown)
  stop()
})
</script>

<template>
  <AsyncState :query="accounts" :what="t('chat.accounts')">
    <div v-if="rows.length === 0" class="tp-scroll chat-empty">
      <section class="empty-hero">
        <Tile icon="chat" size="l" />
        <div class="empty-copy">
          <h1>{{ t('chat.emptyTitle') }}</h1>
          <p class="tp-sub">{{ t('chat.emptyHint') }}</p>
        </div>
        <UiButton v-if="canAdd" kind="primary" icon="plus" @click="signIn.open({ kind: 'add', use: 'chat' })">{{ t('chat.addAccount') }}</UiButton>
      </section>
      <section v-if="canAdd && chatVendors.length" class="empty-vendors">
        <h2>{{ t('chat.pickSite') }}</h2>
        <div class="site-grid">
          <button
            v-for="v in chatVendors"
            :key="v.id"
            type="button"
            class="site-card"
            @click="signIn.open({ kind: 'add', vendorId: v.id, use: 'chat' })"
          >
            <Tile :icon="v.icon" />
            <b class="tp-strong tp-ellipsis">{{ vendorName(v) }}</b>
            <Icon name="plus" :size="15" class="site-plus" />
          </button>
        </div>
      </section>
    </div>
    <div v-else class="chat" :class="{ narrow: choice.narrow }">
      <ChatList
        v-model:narrow="choice.narrow"
        :groups="groups"
        :rows="rows"
        :current="current"
        :open="open"
        :folded="choice.foldedVendors"
        :now="now"
        :can-add="canAdd"
        @choose="choose"
        @fold="choice.fold"
        @add="signIn.open({ kind: 'add', use: 'chat' })"
      />
      <section v-if="current" class="page">
        <div v-if="restorableRows.length" class="restore-bar">
          <span class="tp-sub">{{ t('chat.restoreHint', { count: restorableRows.length }) }}</span>
          <UiButton size="s" kind="primary" icon="refresh" :loading="restoring" @click="restoreLastTabs">
            {{ t('chat.restoreTabs', { count: restorableRows.length }) }}
          </UiButton>
          <IconButton icon="x" :label="t('chat.dismissRestore')" @click="dismissRestore" />
        </div>
        <ChatTabs
          :tabs="openTabs"
          :active-account-id="current.login.account_id"
          :can-add="canAdd"
          @select="choose"
          @close="closeTab"
          @close-others="closeOtherTabs"
          @reorder="reorderTabs"
          @add="signIn.open({ kind: 'add', use: 'chat' })"
        />
        <ChatBar :row="current" :provider="provider" :view-id="inApp?.id">
          <template v-if="inApp">
            <IconButton icon="back" :label="t('chat.back')" @click="embedded.back(inApp.id)" />
            <IconButton icon="next" :label="t('chat.forward')" @click="embedded.forward(inApp.id)" />
            <IconButton icon="globe" :label="t('chat.home')" @click="embedded.home(inApp.id)" />
            <IconButton icon="refresh" :label="t('chat.reload')" @click="embedded.reload(inApp.id)" />
            <UiButton kind="link" class="zoom" :aria-label="t('chat.zoom', { percent: inApp.zoom })" @click="pages.zoom(inApp, nextZoom(inApp.zoom))">
              {{ inApp.zoom }}%
            </UiButton>
            <IconButton v-if="!isDetached" icon="open" :label="t('chat.detach')" @click="detach" />
            <IconButton icon="x" :label="t('chat.closePage')" :disabled="pages.isBusy(`close:${inApp.id}`)" @click="closeTab(inApp)" />
          </template>
        </ChatBar>
        <!-- Persistent stage (no :key, kept alive with v-show) so switching tabs swaps native webviews atomically with zero unmount flash -->
        <EmbeddedStage
          v-if="hasEmbedded"
          v-show="!!inApp"
          v-model:detached="isDetached"
          :view="inApp"
          :icon="icon"
          @outside="current && pages.openOutside(current.login.account_id)"
        />
        <WindowStage
          v-if="!inApp"
          :key="current.login.account_id"
          :account="current.account"
          :provider="provider"
          :icon="icon"
          :view="view"
          :needs-login="needsLogin"
          :busy="pages.isBusy(`open:${current.login.account_id}`)"
          @open="pages.open(current.login.account_id)"
          @in-app="pages.preferEmbedded(current.login.account_id)"
          @close="view && pages.close(view)"
          @confirm="view && pages.confirmSignIn(view)"
        />
      </section>
    </div>
  </AsyncState>
</template>

<style scoped>
/* The page fills the panel to its edges: it takes back the panel's own margin. */
.chat {
  display: grid;
  flex: 1;
  grid-template-columns: 252px minmax(0, 1fr);
  min-height: 0;
  margin: -22px -28px -20px;
}

.chat.narrow {
  grid-template-columns: 72px minmax(0, 1fr);
}

.page {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.restore-bar {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
  padding: 6px 12px 6px 18px;
  border-bottom: 1px solid var(--tp-border);
  background: var(--tp-soft);
}

.restore-bar .tp-sub {
  flex: 1;
}

.zoom {
  min-width: 48px;
  font-variant-numeric: tabular-nums;
}

.chat-empty {
  display: grid;
  align-content: start;
  gap: 20px;
  max-width: 860px;
  padding-top: 8px;
}

.empty-hero {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  padding: 20px 22px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
}

.empty-copy {
  display: grid;
  flex: 1;
  min-width: 220px;
  gap: 4px;
}

.empty-copy h1 {
  margin: 0;
  font-size: 19px;
  font-weight: 640;
}

.empty-vendors {
  display: grid;
  gap: 10px;
}

.empty-vendors h2 {
  margin: 0;
  color: var(--tp-text-muted);
  font-size: 13px;
  font-weight: 600;
}

.site-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
  gap: 10px;
}

.site-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s,
    background-color 0.16s;
}

.site-card:hover {
  border-color: var(--tp-secondary);
  background: var(--tp-soft);
}

.site-card b {
  flex: 1;
  min-width: 0;
}

.site-plus {
  flex: none;
  color: var(--tp-text-faint);
}

@media (max-width: 860px) {
  .chat {
    grid-template-columns: 216px minmax(0, 1fr);
    margin: -16px;
  }
}

@media (max-width: 760px) {
  .chat,
  .chat.narrow {
    grid-template-columns: 1fr;
    margin: 0;
  }

  .page {
    order: -1;
  }
}
</style>
