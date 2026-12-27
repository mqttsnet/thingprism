<script setup lang="ts">
import { leftText } from '../quota'
import type { Account } from '../api'
import { useVendors } from '../vendors'
import { t } from '@/shared/i18n/text'
import Tile from '@/shared/ui/Tile.vue'

/** Ticking several accounts: who belongs to a pool, who takes a proxy. Values are login ids. */
export interface PickableAccount {
  id: string
  account: Account
}

defineProps<{ options: readonly PickableAccount[]; label: string }>()
const chosen = defineModel<ReadonlySet<string>>({ required: true })
const { vendorIcon } = useVendors()

function toggle(id: string) {
  const next = new Set(chosen.value)
  if (!next.delete(id)) next.add(id)
  chosen.value = next
}
const left = ({ id, account }: PickableAccount) => {
  const login = account.logins.find((l) => l.account_id === id)
  return login?.status === 'needs_login' ? t('accountState.needs_login') : leftText({ quota: login?.quota ?? null })
}
</script>

<template>
  <div v-if="options.length" class="picker" role="group" :aria-label="label">
    <label v-for="option in options" :key="option.id">
      <input type="checkbox" :checked="chosen.has(option.id)" @change="toggle(option.id)" />
      <Tile :icon="vendorIcon(option.account.vendor_id)" size="s" />
      <b class="tp-ellipsis">{{ option.account.name }}</b>
      <span class="tp-sub">{{ left(option) }}</span>
    </label>
  </div>
  <p v-else class="tp-sub none">{{ t('accounts.nonePickable') }}</p>
</template>

<style scoped>
.picker {
  overflow-y: auto;
  max-height: 300px;
  margin: 14px -8px 0;
}

label {
  display: flex;
  align-items: center;
  gap: 11px;
  min-height: 46px;
  padding: 0 8px;
  border-radius: var(--tp-radius);
  cursor: pointer;
}

label:hover {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

b {
  flex: 1;
  font-weight: 500;
}

.none {
  margin-top: 16px;
}
</style>
