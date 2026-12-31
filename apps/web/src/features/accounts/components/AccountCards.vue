<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import { parsePinned, togglePinned } from '@/shared/lib/pinned'
import { daysLeft, expiryText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'

import type { Account } from '../api'
import type { StateContext } from '../state'
import AccountButtons from './AccountButtons.vue'
import AccountName from './AccountName.vue'
import AccountStateText from './AccountStateText.vue'
import QuotaBars from './QuotaBars.vue'

/** The same accounts as cards, for a few of them or a narrow window. */
defineProps<{ accounts: readonly Account[]; context: StateContext; current?: string | null }>()
const selected = defineModel<ReadonlySet<string>>('selected')
const emit = defineEmits<{ open: [id: string] }>()
const preferences = usePreferences()
const pinned = computed(() => parsePinned(preferences.pinnedAccounts))
const SOON_DAYS = 7

function togglePin(id: string) {
  preferences.pinnedAccounts = togglePinned(preferences.pinnedAccounts, id)
}

function expiryBadge(account: Account, now: Date): string | null {
  const left = daysLeft(account.expires_on, now)
  return left !== null && left <= SOON_DAYS ? expiryText(left) : null
}

function toggle(id: string) {
  if (!selected.value) return
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selected.value = next
}
</script>

<template>
  <ul class="cards">
    <li v-for="account in accounts" :key="account.id" data-testid="account-item" :class="{ active: account.id === current }" @click="emit('open', account.id)">
      <div class="head">
        <label v-if="selected" class="pick" @click.stop>
          <input
            type="checkbox"
            class="tp-checkbox"
            :checked="selected.has(account.id)"
            :aria-label="t('accounts.select', { name: account.name })"
            @change="toggle(account.id)"
          />
        </label>
        <button type="button" class="open" @click.stop="emit('open', account.id)"><AccountName :account="account" plain /></button>
        <span v-if="account.is_default && account.kind === 'tool'" class="default-badge">{{ t('accounts.clientAuth.currentBadge') }}</span>
        <button
          v-if="pinned.has(account.id)"
          type="button"
          class="pin-chip"
          :title="t('accounts.action.unpin')"
          :aria-label="t('accounts.action.unpin')"
          @click.stop="togglePin(account.id)"
        >
          <Icon name="pin" :size="12" />
        </button>
        <span v-if="expiryBadge(account, context.now)" class="expiry-badge">{{ expiryBadge(account, context.now) }}</span>
        <span v-else-if="account.plan" class="plan">{{ account.plan }}</span>
      </div>
      <QuotaBars :account="account" :low-percent="context.lowPercent" :now="context.now" />
      <div v-if="account.tags.length" class="tags">
        <span v-for="tag in account.tags.slice(0, 2)" :key="tag" class="tag">{{ tag }}</span>
        <span v-if="account.tags.length > 2" class="tag">+{{ account.tags.length - 2 }}</span>
      </div>
      <div class="foot">
        <AccountStateText :account="account" :context="context" class="tp-sub" />
        <AccountButtons :account="account" />
      </div>
    </li>
  </ul>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(268px, 100%), 1fr));
  gap: 12px;
  padding: 6px 2px 14px;
}

li {
  display: grid;
  gap: 12px;
  padding: 15px 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  cursor: pointer;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    border-color 0.16s,
    box-shadow 0.16s;
  content-visibility: auto;
  contain-intrinsic-size: auto 156px;
}

li:hover {
  border-color: var(--tp-text-faint);
}

li.active {
  border-color: var(--tp-secondary);
  box-shadow: var(--tp-raised-shadow);
}

li:active:not(:has(button:active)) {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

.head,
.foot {
  display: flex;
  align-items: center;
  gap: 8px;
}

.pick {
  display: inline-flex;
  flex: none;
  cursor: pointer;
}

.open {
  flex: 1;
  min-width: 0;
}

.foot > :first-child {
  flex: 1;
}

.plan {
  flex: none;
  padding: 1px 8px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft-strong);
  font-size: 11.5px;
  font-weight: 600;
}

.pin-chip {
  display: grid;
  flex: none;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: color-mix(in srgb, var(--tp-secondary) 14%, transparent);
  color: var(--tp-secondary);
  cursor: pointer;
}

.expiry-badge {
  flex: none;
  padding: 1px 8px;
  border-radius: var(--tp-radius-s);
  background: color-mix(in srgb, var(--tp-warning) 15%, transparent);
  color: var(--tp-warning);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}

.default-badge {
  flex: none;
  padding: 1px 8px;
  border-radius: var(--tp-radius-s);
  background: color-mix(in srgb, var(--tp-secondary) 16%, transparent);
  color: var(--tp-secondary);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.tag {
  padding: 1px 7px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 11.5px;
}

li :deep(.bars) {
  width: auto;
}
</style>
