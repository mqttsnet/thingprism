<script setup lang="ts">
import { useAccountColors } from '@/features/accounts/colors'
import { leadWindow, leftText, resetText } from '@/features/accounts/quota'
import { vendorName } from '@/features/accounts/vendors'
import { useProxies } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { operatingSystem } from '@/shared/native/platform'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { levelColor } from '@/shared/ui/levels'
import Meter from '@/shared/ui/Meter.vue'

import { initial, type ChatGroup, type ChatRow } from '../list'

/** The accounts that can chat, by vendor. Narrow: only their discs, to leave the page more room. */
const props = defineProps<{
  groups: readonly ChatGroup[]
  /** All rows in order, for the shortcuts. */
  rows: readonly ChatRow[]
  current: ChatRow | undefined
  open: ReadonlySet<string>
  folded: readonly string[]
  now: Date
  canAdd?: boolean
}>()
const narrow = defineModel<boolean>('narrow', { required: true })
const emit = defineEmits<{ choose: [row: ChatRow]; fold: [vendorId: string]; add: [] }>()

const colour = useAccountColors()
const proxies = useProxies()
const workspaceId = useWorkspaceId()
const key = operatingSystem() === 'mac' ? '⌘' : 'Ctrl '

function flagOf(row: ChatRow): string | undefined {
  const proxy = row.account.proxy_id ? proxies.byId.value.get(row.account.proxy_id) : undefined
  return proxy ? (exitOf(proxy)?.country ?? undefined) : undefined
}

const isFolded = (group: ChatGroup) => !narrow.value && props.folded.includes(group.vendor.id)
const shortcut = (row: ChatRow) => {
  const at = props.rows.indexOf(row)
  return at >= 0 && at < 9 ? `${key}${at + 1}` : undefined
}

function quotaPercent({ account, login }: ChatRow): number | null {
  if (login.status === 'needs_login') return null
  const quota = login.quota?.windows?.length ? login.quota : account.quota
  const remaining = leadWindow({ quota })?.remaining
  return remaining == null ? null : remaining
}

function second({ account, login }: ChatRow): string {
  if (login.status === 'needs_login') return t('chat.signInFirst')
  const quota = login.quota?.windows?.length ? login.quota : account.quota
  const window = leadWindow({ quota })
  if (window && (window.remaining != null || window.amount != null)) {
    return [leftText({ quota }), resetText(window, props.now)].filter(Boolean).join(' · ')
  }
  return login.plan ?? t('chat.ready')
}
</script>

<template>
  <aside class="list" :class="{ narrow }" :aria-label="t('chat.accounts')">
    <header>
      <h1 :class="{ 'tp-visually-hidden': narrow }">{{ t('chat.title') }}</h1>
      <IconButton v-if="!narrow && canAdd" icon="plus" :label="t('chat.addAccount')" @click="emit('add')" />
      <IconButton icon="rows" :label="t(narrow ? 'chat.widen' : 'chat.narrow')" :pressed="narrow" @click="narrow = !narrow" />
    </header>
    <nav class="rows">
      <section v-for="group in groups" :key="group.vendor.id">
        <button
          type="button"
          class="group"
          :aria-expanded="!isFolded(group)"
          :title="vendorName(group.vendor)"
          :disabled="narrow"
          @click="emit('fold', group.vendor.id)"
        >
          <Icon :name="group.vendor.icon" :size="16" />
          <template v-if="!narrow">
            <b>{{ vendorName(group.vendor) }}</b>
            <span class="count">{{ group.rows.length }}</span>
            <Icon name="down" :size="16" class="arrow" />
          </template>
        </button>
        <template v-if="!isFolded(group)">
          <button
            v-for="row in group.rows"
            :key="row.login.account_id"
            type="button"
            class="row"
            :aria-current="row.login.account_id === current?.login.account_id ? 'page' : undefined"
            :title="narrow ? row.account.name : undefined"
            @click="emit('choose', row)"
          >
            <span class="disc" :style="{ '--c': colour(row.account.color) }" aria-hidden="true">
              {{ initial(row.account.name, group.vendor.name) }}
              <i v-if="open.has(row.login.account_id)" class="dot" />
            </span>
            <span v-if="!narrow" class="words">
              <span class="name-line">
                <b class="tp-ellipsis">{{ row.account.name }}</b>
                <Flag v-if="flagOf(row)" :country="flagOf(row)" size="xs" />
              </span>
              <span class="tp-sub tp-ellipsis" :class="{ 'tp-warn': row.login.status === 'needs_login' }">{{ second(row) }}</span>
              <Meter
                v-if="quotaPercent(row) !== null"
                class="mini-meter"
                :value="quotaPercent(row)"
                :label="row.account.name"
                :color="levelColor(quotaPercent(row), { fine: colour(row.account.color) })"
                :height="3"
              />
            </span>
            <span v-else class="tp-visually-hidden">{{ row.account.name }}</span>
            <span v-if="open.has(row.login.account_id)" class="tp-visually-hidden">{{ t('chat.isOpen') }}</span>
            <kbd v-if="!narrow && shortcut(row)" aria-hidden="true">{{ shortcut(row) }}</kbd>
          </button>
        </template>
      </section>
    </nav>
    <RouterLink v-if="!narrow" class="manage" :to="{ name: 'accounts', params: { workspaceId } }">
      <Icon name="users" :size="16" />{{ t('chat.manage') }}
    </RouterLink>
  </aside>
</template>

<style scoped>
.list {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--tp-border);
  background: color-mix(in srgb, var(--tp-soft) 60%, transparent);
}

header {
  display: flex;
  align-items: center;
  height: 52px;
  padding: 6px 10px 0 18px;
}

h1 {
  flex: 1;
  font-size: 19px;
  font-weight: 650;
}

.rows {
  flex: 1;
  overflow: auto;
  padding: 4px 10px 10px;
}

.group {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 12px 8px 6px;
  border-radius: var(--tp-radius-m);
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.group b {
  color: var(--tp-text);
  font-weight: 600;
}

.count {
  flex: 1;
  text-align: left;
}

.arrow {
  opacity: 0.6;
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

.group[aria-expanded='false'] .arrow {
  transform: rotate(-90deg);
}

.row {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 7px 8px;
  border-radius: var(--tp-radius);
  text-align: left;
  transition:
    background 0.16s,
    transform var(--tp-spring-time) var(--tp-spring);
}

.row:hover {
  background: var(--tp-soft-strong);
}

.row:active {
  transform: scale(0.98);
  transition-duration: 0.06s;
}

.row[aria-current] {
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
}

.disc {
  position: relative;
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
  border-radius: 50%;
  background: var(--c);
  color: var(--tp-surface);
  font-size: 13.5px;
  font-weight: 650;
}

.dot {
  position: absolute;
  right: -1px;
  bottom: -1px;
  width: 10px;
  height: 10px;
  border: 2px solid var(--tp-surface);
  border-radius: 50%;
  background: var(--tp-success);
}

.words {
  display: grid;
  min-width: 0;
  font-size: 13.5px;
}

.words b {
  font-weight: 550;
}

.name-line {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.words .tp-sub {
  font-size: 12px;
}

.mini-meter {
  margin-top: 3px;
}

kbd {
  padding: 0;
  background: none;
  color: var(--tp-text-muted);
  font-family: inherit;
  font-size: 11.5px;
  white-space: nowrap;
  opacity: 0;
}

.row:hover kbd,
.row:focus-visible kbd {
  opacity: 1;
}

.manage {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 10px 10px;
  padding: 10px 8px;
  border-radius: var(--tp-radius);
  color: var(--tp-text-muted);
  font-size: 13px;
  text-decoration: none;
}

.manage:hover {
  background: var(--tp-soft-strong);
}

.narrow header {
  justify-content: center;
  padding: 6px 0 0;
}

.narrow .rows {
  padding: 2px 8px 12px;
}

.narrow .group {
  justify-content: center;
  padding: 10px 0 4px;
}

.narrow .row {
  grid-template-columns: 1fr;
  justify-items: center;
  padding: 7px 0;
}
</style>
