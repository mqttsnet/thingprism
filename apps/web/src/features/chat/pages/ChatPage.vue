<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { covered } from '@/shared/ui/overlays'
import UiButton from '@/shared/ui/UiButton.vue'

import ChatBar from '../components/ChatBar.vue'
import ChatList from '../components/ChatList.vue'
import EmbeddedStage from '../components/EmbeddedStage.vue'
import WindowStage from '../components/WindowStage.vue'
import { embedded, nextZoom } from '../embedded'
import { chatGroups, findRow, inOrder, shortcutIndex, type ChatRow } from '../list'
import { useChatChoice, useChatPages } from '../useChat'

/** 对话: every account that can chat in one list, and the official page of the one that is chosen. */
const accounts = useAccounts()
const { vendors, providerById } = useVendors()
const pages = useChatPages()
const choice = useChatChoice()
const signIn = useSignInFlow()
const now = useNow()
/** Another page asks for an account: `?id=`. It is opened at once, because that was the button. */
const asked = useQueryParam('id')

const groups = computed(() => chatGroups(accounts.data.value ?? [], vendors.value))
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

function onKeydown(event: KeyboardEvent) {
  const row = covered.value ? undefined : rows.value[shortcutIndex(event) ?? -1]
  if (!row) return
  event.preventDefault()
  choose(row)
}
onMounted(() => globalThis.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  globalThis.removeEventListener('keydown', onKeydown)
  stop()
})
</script>

<template>
  <AsyncState :query="accounts" :what="t('chat.accounts')">
    <h1 v-if="rows.length === 0" class="tp-visually-hidden">{{ t('chat.title') }}</h1>
    <EmptyState v-if="rows.length === 0" icon="chat" :title="t('chat.emptyTitle')" :description="t('chat.emptyHint')">
      <UiButton kind="primary" icon="plus" @click="signIn.open({ kind: 'add', use: 'chat' })">{{ t('chat.addAccount') }}</UiButton>
    </EmptyState>
    <div v-else class="chat" :class="{ narrow: choice.narrow }">
      <ChatList
        v-model:narrow="choice.narrow"
        :groups="groups"
        :rows="rows"
        :current="current"
        :open="open"
        :folded="choice.foldedVendors"
        :now="now"
        @choose="choose"
        @fold="choice.fold"
      />
      <section v-if="current" class="page">
        <ChatBar :row="current" :provider="provider">
          <template v-if="inApp">
            <IconButton icon="refresh" :label="t('chat.reload')" @click="embedded.reload(inApp.id)" />
            <UiButton kind="link" class="zoom" :aria-label="t('chat.zoom', { percent: inApp.zoom })" @click="pages.zoom(inApp, nextZoom(inApp.zoom))">
              {{ inApp.zoom }}%
            </UiButton>
            <IconButton v-if="!isDetached" icon="open" :label="t('chat.detach')" @click="detach" />
            <IconButton icon="x" :label="t('chat.closePage')" :disabled="pages.busy.value" @click="pages.close(inApp)" />
          </template>
        </ChatBar>
        <EmbeddedStage v-if="inApp" :key="inApp.id" v-model:detached="isDetached" :view="inApp" :icon="icon" @outside="current && pages.openOutside(current.login.account_id)" />
        <WindowStage
          v-else
          :key="current.login.account_id"
          :account="current.account"
          :provider="provider"
          :icon="icon"
          :view="view"
          :needs-login="needsLogin"
          :busy="pages.busy.value"
          @open="pages.open(current.login.account_id)"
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

.zoom {
  min-width: 48px;
  font-variant-numeric: tabular-nums;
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
