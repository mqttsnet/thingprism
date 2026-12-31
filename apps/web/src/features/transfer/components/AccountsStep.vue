<script setup lang="ts">
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { placeText } from '@/features/proxies/texts'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { languageText, zoneText } from '@/shared/lib/region'
import Segmented from '@/shared/ui/Segmented.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { IfHere, IncomingAccount } from '../api'
import { arrives, type Choice } from '../state'

/** What is in the file. New accounts are ticked; for one that is here already there is a choice. */
const props = defineProps<{ accounts: readonly IncomingAccount[]; choice: Choice }>()
const emit = defineEmits<{ toggle: [key: string]; decide: [key: string, ifHere: IfHere]; decideAll: [ifHere: IfHere] }>()
const { vendorIcon } = useVendors()

const WAYS: IfHere[] = ['skip', 'replace', 'both']
const newCount = computed(() => props.accounts.filter((a) => !a.here && !a.problem).length)
const existing = computed(() => props.accounts.filter((a) => a.here && !a.problem))
const problemCount = computed(() => props.accounts.filter((a) => a.problem).length)
const commonIfHere = computed<IfHere | null>(() => {
  if (!existing.value.length) return null
  const first = props.choice.ifHere[existing.value[0]!.key] ?? 'skip'
  return existing.value.every((a) => (props.choice.ifHere[a.key] ?? 'skip') === first) ? first : null
})

function lineOf(account: IncomingAccount): string {
  const zone = account.timezone ? zoneText(account.timezone, new Date()) : ''
  const place = account.proxy ? placeText(account.proxy.exit) || account.proxy.name : t('accounts.direct')
  return [place, zone, account.locale ? languageText(account.locale) : ''].filter(Boolean).join(' · ')
}

function hereText(account: IncomingAccount): string {
  return account.here_name && account.here_name !== account.name ? t('transfer.here.named', { name: account.here_name }) : t('transfer.here.is')
}
</script>

<template>
  <template v-if="accounts.length">
    <div v-if="existing.length || problemCount" class="summary">
      <div class="counts">
        <span v-if="newCount" class="pill pill-new">{{ t('transfer.import.summaryNew', { count: newCount }) }}</span>
        <span v-if="existing.length" class="pill pill-here">{{ t('transfer.import.summaryHere', { count: existing.length }) }}</span>
        <span v-if="problemCount" class="pill pill-warn">{{ t('transfer.import.summaryProblem', { count: problemCount }) }}</span>
      </div>
      <div v-if="existing.length >= 2" class="bulk">
        <span class="tp-sub">{{ t('transfer.here.all') }}</span>
        <Segmented
          :model-value="commonIfHere"
          :label="t('transfer.here.all')"
          :options="WAYS.map((value) => ({ value, label: t(`transfer.here.${value}`) }))"
          @update:model-value="(value) => value && emit('decideAll', value)"
        />
      </div>
    </div>
    <ul class="list">
      <li v-for="account in accounts" :key="account.key" :class="{ off: account.problem }">
        <component :is="account.here || account.problem ? 'div' : 'label'" class="row">
          <input
            v-if="!account.here"
            type="checkbox"
            :checked="choice.chosen.has(account.key)"
            :disabled="!!account.problem"
            :aria-label="t('transfer.import.select', { name: account.name })"
            @change="emit('toggle', account.key)"
          />
          <Tile :icon="vendorIcon(account.vendor_id)" size="s" />
          <span class="words">
            <b class="tp-ellipsis">{{ account.name }}</b>
            <span class="tp-sub tp-ellipsis">{{ lineOf(account) }}</span>
            <span v-if="account.problem" class="tp-sub tp-warn">{{ reasonText(account.problem) }}</span>
            <span v-else class="tp-sub">{{ account.here ? hereText(account) : t(`transfer.signIn.${arrives(account)}`) }}</span>
          </span>
        </component>
        <Segmented
          v-if="account.here && !account.problem"
          :model-value="choice.ifHere[account.key] ?? 'skip'"
          :label="t('transfer.here.what', { name: account.name })"
          :options="WAYS.map((value) => ({ value, label: t(`transfer.here.${value}`) }))"
          @update:model-value="(value) => value && emit('decide', account.key, value)"
        />
      </li>
    </ul>
  </template>
  <p v-else class="tp-sub none">{{ t('transfer.import.nothing') }}</p>
</template>

<style scoped>
.summary {
  display: grid;
  gap: 8px;
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.counts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pill {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 550;
}

.pill-new {
  background: color-mix(in srgb, var(--tp-success) 14%, transparent);
  color: var(--tp-success);
}

.pill-here {
  background: color-mix(in srgb, var(--tp-secondary) 14%, transparent);
  color: var(--tp-secondary);
}

.pill-warn {
  background: color-mix(in srgb, var(--tp-warning) 16%, transparent);
  color: var(--tp-warning);
}

.bulk {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.list {
  display: grid;
  gap: 2px;
  margin: 12px -8px 0;
}

li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  padding: 8px;
  border-radius: var(--tp-radius);
}

li:has(label:hover) {
  background: var(--tp-soft);
}

.row {
  display: flex;
  flex: 1 1 190px;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

label.row {
  cursor: pointer;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}

.off b {
  color: var(--tp-text-muted);
}

.none {
  margin-top: 16px;
}
</style>
