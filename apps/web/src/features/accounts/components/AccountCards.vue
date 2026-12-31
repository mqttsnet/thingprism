<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import { parsePinned, togglePinned } from '@/shared/lib/pinned'
import { daysLeft, expiryText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'

import type { Account } from '../api'
import type { StateContext } from '../state'
import { useVendors, type Provider } from '../vendors'
import AccountButtons from './AccountButtons.vue'
import AccountName from './AccountName.vue'
import AccountStateText from './AccountStateText.vue'
import ClientAuthSwitchSheet from './ClientAuthSwitchSheet.vue'
import QuotaBars from './QuotaBars.vue'

/** The same accounts as cards. The box to select one lies under its logo and shows itself when it is wanted. */
defineProps<{ accounts: readonly Account[]; context: StateContext; current?: string | null }>()
const selected = defineModel<ReadonlySet<string>>('selected')
const emit = defineEmits<{ open: [id: string] }>()
const preferences = usePreferences()
const pinned = computed(() => parsePinned(preferences.pinnedAccounts))
const { providerById, providerName } = useVendors()
const SOON_DAYS = 7
const TAGS = 2

/** The tool whose default is being changed. */
const switching = ref<Provider | null>(null)
const choosing = computed({ get: () => switching.value !== null, set: (open) => !open && (switching.value = null) })

function togglePin(id: string) {
  preferences.pinnedAccounts = togglePinned(preferences.pinnedAccounts, id)
}

function expiry(account: Account, now: Date): string | null {
  const left = daysLeft(account.expires_on, now)
  return left !== null && left <= SOON_DAYS ? expiryText(left) : null
}

const isDefault = (account: Account) => account.is_default && account.kind === 'tool'

function toggle(id: string) {
  if (!selected.value) return
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selected.value = next
}
</script>

<template>
  <ul class="cards" :class="{ picking: !!selected?.size }">
    <li v-for="account in accounts" :key="account.id" data-testid="account-item" :class="{ active: account.id === current }" @click="emit('open', account.id)">
      <div class="head">
        <button type="button" class="open" @click.stop="emit('open', account.id)"><AccountName :account="account" plain /></button>
        <label v-if="selected" class="pick" @click.stop>
          <input
            type="checkbox"
            class="tp-checkbox"
            :checked="selected.has(account.id)"
            :aria-label="t('accounts.select', { name: account.name })"
            @change="toggle(account.id)"
          />
        </label>
        <button
          v-if="pinned.has(account.id)"
          type="button"
          class="pin"
          :title="t('accounts.action.unpin')"
          :aria-label="t('accounts.unpinNamed', { name: account.name })"
          @click.stop="togglePin(account.id)"
        >
          <Icon name="pin" :size="14" />
        </button>
        <span v-if="account.plan" class="tp-tag">{{ account.plan }}</span>
      </div>
      <QuotaBars :account="account" :low-percent="context.lowPercent" :now="context.now" />
      <div v-if="account.tags.length || isDefault(account)" class="tags">
        <button
          v-if="isDefault(account)"
          type="button"
          class="tp-tag default"
          :title="t('accounts.clientAuth.openSwitcher', { tool: providerName(account.provider) })"
          @click.stop="switching = providerById.get(account.provider) ?? null"
        >
          {{ t('common.default') }}
        </button>
        <span v-for="tag in account.tags.slice(0, TAGS)" :key="tag" class="tp-tag">{{ tag }}</span>
        <span v-if="account.tags.length > TAGS" class="tp-tag" :title="account.tags.slice(TAGS).join(', ')">+{{ account.tags.length - TAGS }}</span>
      </div>
      <div class="foot">
        <span class="how tp-sub">
          <AccountStateText :account="account" :context="context" />
          <span v-if="expiry(account, context.now)" class="tp-warn">{{ expiry(account, context.now) }}</span>
        </span>
        <AccountButtons :account="account" />
      </div>
    </li>
  </ul>
  <ClientAuthSwitchSheet v-model:open="choosing" :provider="switching" />
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(268px, 100%), 1fr));
  gap: 12px;
  padding: 6px 2px 14px;
}

li {
  display: flex;
  flex-direction: column;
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

.head {
  position: relative;
}

.foot {
  margin-top: auto;
}

/* Over the logo, which it takes the place of. */
.pick {
  position: absolute;
  inset: 0 auto 0 0;
  display: grid;
  place-items: center;
  width: 36px;
  background: var(--tp-surface);
  opacity: 0;
  cursor: pointer;
  transition: opacity 0.14s;
}

li:hover .pick,
.pick:focus-within,
.picking .pick {
  opacity: 1;
}

.open {
  flex: 1;
  min-width: 0;
}

.how {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: 0 10px;
  min-width: 0;
}

.pin {
  display: grid;
  flex: none;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: var(--tp-radius-s);
  color: var(--tp-text-muted);
}

.pin:hover,
.default:hover {
  background: var(--tp-soft-strong);
  color: var(--tp-text);
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

/* A finger has nothing to hover with. */
@media (hover: none) {
  .pick {
    position: static;
    order: 1;
    width: auto;
    opacity: 1;
  }
}

li :deep(.bars) {
  width: auto;
}
</style>
