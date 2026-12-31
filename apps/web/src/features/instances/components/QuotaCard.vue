<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { mainWindows, metered, resetText, windowLabel, windowValue } from '@/features/accounts/quota'
import { meterColor, type StateContext } from '@/features/accounts/state'
import { useVendors } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import Meter from '@/shared/ui/Meter.vue'
import { RowOf } from '@/shared/ui/row'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { AccountInUse } from '../inUse'
import { useWindowForm } from '../windowForm'

/** One account at work: every limit it has, when it comes back, and which windows use it. */
const props = defineProps<{ entry: AccountInUse; context: StateContext }>()
const emit = defineEmits<{ done: [] }>()

const router = useRouter()
const workspaceId = useWorkspaceId()
const form = useWindowForm()
const { vendorIcon, vendorLabel } = useVendors()
const limits = computed(() => {
  const quota = props.entry.login.quota?.windows?.length ? props.entry.login.quota : props.entry.account.quota
  return mainWindows({ quota })
})

function change(windowId: string) {
  emit('done')
  form.switching = windowId
}
function openChat() {
  emit('done')
  void router.push({ name: 'chat', params: { workspaceId: workspaceId.value }, query: { id: props.entry.account.id } })
}
function details() {
  emit('done')
  void router.push({ name: 'accounts', params: { workspaceId: workspaceId.value }, query: { id: props.entry.account.id } })
}
</script>

<template>
  <div class="card">
    <div class="head">
      <Tile :icon="vendorIcon(entry.account.vendor_id)" />
      <span class="words">
        <b class="tp-strong">{{ entry.account.name }}</b>
        <span class="tp-sub">{{ [vendorLabel(entry.account.vendor_id), entry.login.plan].filter(Boolean).join(' · ') }}</span>
      </span>
    </div>
    <div v-for="limit in limits" :key="`${limit.kind}/${limit.scope}`" class="limit">
      <span>{{ windowLabel(entry.login.provider, limit) }}</span>
      <Meter
        :value="limit.remaining"
        :label="windowLabel(entry.login.provider, limit, 'long')"
        :color="meterColor(entry.account, limit.remaining ?? null, context.lowPercent)"
        :height="5"
      />
      <b class="tp-number">{{ windowValue(limit) }}</b>
      <span class="tp-sub">{{ resetText(limit, context.now) }}</span>
    </div>
    <p v-if="!limits.length" class="tp-sub unknown">{{ t(metered({ kind: entry.account.kind, quota: entry.login.quota }) ? 'quota.metered' : 'quota.unknown') }}</p>
    <hr />
    <div v-if="entry.chatView" class="window">
      <span class="words">
        <span class="tp-ellipsis">{{ entry.chatView.title || t('chat.title') }}</span>
        <span class="tp-sub" :class="{ 'tp-warn': entry.chatView.state === 'cut' }">
          {{ t(entry.chatView.state === 'cut' ? 'chat.cut' : 'chat.isOpen') }}
        </span>
      </span>
      <UiButton size="s" icon="chat" @click="openChat">{{ t('chat.open') }}</UiButton>
    </div>
    <div v-for="window in entry.windows" :key="window.id" class="window">
      <span class="words">
        <span class="tp-ellipsis">{{ window.name }}</span>
        <span class="tp-sub">{{ t(`windows.state.${window.state}`) }}</span>
      </span>
      <RowOf :name="window.name"><UiButton v-if="window.mine" size="s" icon="swap" @click="change(window.id)">{{ t('windows.switch') }}</UiButton></RowOf>
    </div>
    <UiButton kind="link" @click="details">{{ t('windows.accountDetails') }}</UiButton>
  </div>
</template>

<style scoped>
.card {
  padding: 12px;
}

.head,
.window {
  display: flex;
  align-items: center;
  gap: 10px;
}

.head {
  padding-bottom: 8px;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

.limit {
  display: grid;
  grid-template-columns: 40px minmax(40px, 1fr) 42px 88px;
  gap: 8px;
  align-items: center;
  min-height: 26px;
  font-size: 12.5px;
}

.limit b {
  font-weight: 500;
  text-align: right;
}

.limit .tp-sub {
  text-align: right;
}

.window {
  min-height: 44px;
}

hr {
  margin: 8px 0;
  border: 0;
  border-top: 1px solid var(--tp-border);
}
</style>
