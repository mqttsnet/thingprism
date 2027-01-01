<script setup lang="ts">
import { computed, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import SearchField from '@/shared/ui/SearchField.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccounts, type Account } from '../api'
import { leftText } from '../quota'
import { apartText } from '../state'
import { useVendors } from '../vendors'

/** Ticking several accounts: searchable, full-width readable names and quick bulk selection. */
export interface PickableAccount {
  id: string
  account: Account
}

const props = defineProps<{ options: readonly PickableAccount[]; label: string }>()
const chosen = defineModel<ReadonlySet<string>>({ required: true })
const { shared } = useAccounts()
const { vendorIcon, providerName } = useVendors()
const query = ref('')

const shown = computed(() => {
  const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return props.options
  return props.options.filter(({ id, account }) => {
    const login = account.logins.find((l) => l.account_id === id)
    const hay = [account.name, account.email ?? '', login ? providerName(login.provider) : '', ...account.tags]
      .join(' ')
      .toLowerCase()
    return words.every((w) => hay.includes(w))
  })
})

function toggle(id: string) {
  const next = new Set(chosen.value)
  if (!next.delete(id)) next.add(id)
  chosen.value = next
}

function selectAllShown() {
  const next = new Set(chosen.value)
  for (const o of shown.value) next.add(o.id)
  chosen.value = next
}

function clearSelection() {
  chosen.value = new Set()
}

const left = ({ id, account }: PickableAccount) => {
  const login = account.logins.find((l) => l.account_id === id)
  return login?.status === 'needs_login' ? t('accountState.needs_login') : leftText({ quota: login?.quota ?? null })
}

const meta = ({ id, account }: PickableAccount) => {
  const login = account.logins.find((l) => l.account_id === id)
  return [login ? providerName(login.provider) : '', apartText(account, shared.value), account.email ?? ''].filter(Boolean).join(' · ')
}
</script>

<template>
  <template v-if="options.length">
    <div v-if="options.length >= 5" class="bar">
      <SearchField v-model="query" :label="t('ui.searchOptions')" :placeholder="t('ui.searchOptions')" class="search" />
      <span class="tp-sub count">{{ t('ui.selectedCount', { count: chosen.size }) }}</span>
      <UiButton kind="link" size="s" @click="selectAllShown">{{ t('ui.selectAll') }}</UiButton>
      <UiButton v-if="chosen.size" kind="link" size="s" @click="clearSelection">{{ t('ui.clearSelection') }}</UiButton>
    </div>
    <div v-if="shown.length" class="picker" role="group" :aria-label="label">
      <label v-for="option in shown" :key="option.id">
        <input type="checkbox" :checked="chosen.has(option.id)" @change="toggle(option.id)" />
        <Tile :icon="vendorIcon(option.account.vendor_id)" size="s" />
        <span class="info">
          <b>{{ option.account.name }}</b>
          <span v-if="meta(option)" class="tp-sub">{{ meta(option) }}</span>
        </span>
        <span class="tp-sub left">{{ left(option) }}</span>
      </label>
    </div>
    <p v-else class="tp-sub none">{{ t('ui.noMatchingOptions') }}</p>
  </template>
  <p v-else class="tp-sub none">{{ t('accounts.nonePickable') }}</p>
</template>

<style scoped>
.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}

.search {
  flex: 1 1 200px;
}

.count {
  font-size: 12.5px;
  white-space: nowrap;
}

.picker {
  overflow-y: auto;
  max-height: 360px;
  margin: 12px -8px 0;
}

label {
  display: flex;
  align-items: center;
  gap: 11px;
  min-height: 48px;
  padding: 6px 8px;
  border-radius: var(--tp-radius);
  cursor: pointer;
}

label:hover {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

.info {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 1px;
}

b {
  font-weight: 550;
  overflow-wrap: anywhere;
}

.info .tp-sub {
  font-size: 12px;
  overflow-wrap: anywhere;
}

.left {
  flex: none;
  white-space: nowrap;
}

.none {
  margin-top: 16px;
}
</style>
