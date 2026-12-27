<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useProxies } from '@/features/proxies/api'
import { substitutes } from '@/features/proxies/state'
import { placeText } from '@/features/proxies/texts'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { languageText, zoneText } from '@/shared/lib/region'
import Icon from '@/shared/ui/Icon.vue'
import RadioList from '@/shared/ui/RadioList.vue'
import SelectField from '@/shared/ui/SelectField.vue'

import type { AccountCheck, CheckRow, IncomingAccount } from '../api'
import { arrives, noteOf } from '../state'

/** How each account was, and how it will be here: what the settings bring back, and what belongs to the
 * computer and stays as it is. The hardware's values are only shown side by side. */
const props = defineProps<{ accounts: readonly IncomingAccount[]; checks: readonly AccountCheck[] | null; proxy: string }>()
const emit = defineEmits<{ proxy: [id: string] }>()

const proxies = useProxies()
const working = computed(() => {
  const list = proxies.data.value ?? []
  const own = props.accounts.map((a) => a.proxy?.here).find((id) => id && proxies.byId.value.has(id))
  const from = own ? proxies.byId.value.get(own)! : undefined
  // The country it had comes first, whether or not its own proxy is here.
  const country = props.accounts.find((a) => a.proxy?.exit?.country)?.proxy?.exit?.country
  const like = from ?? ({ id: '', exit: country ? { country } : null } as unknown as (typeof list)[number])
  return [...(from ? [from] : []), ...substitutes(list, like)]
})

const way = computed({
  get: () => (props.proxy === 'own' ? 'own' : 'other'),
  set: (next) => emit('proxy', next === 'own' ? 'own' : working.value[0]!.id),
})
const ownHint = computed(() => {
  const own = new Set(props.accounts.map((a) => a.proxy?.key ?? ''))
  if (own.size > 1) return t('transfer.check.ownSeveral')
  const proxy = props.accounts[0]?.proxy
  if (!proxy) return t('transfer.check.ownDirect')
  return [placeText(proxy.exit) || proxy.name, proxy.exit?.ip].filter(Boolean).join(' · ')
})
const ways = computed(() => [
  { value: 'own' as const, icon: 'globe', label: t('transfer.check.own'), hint: ownHint.value },
  ...(working.value.length || props.proxy !== 'own'
    ? [{ value: 'other' as const, icon: 'swap', label: t('transfer.check.other'), hint: t('transfer.check.otherHint') }]
    : []),
])

const key = ref('')
watch(
  () => props.accounts,
  (list) => list.some((a) => a.key === key.value) || (key.value = list[0]?.key ?? ''),
  { immediate: true },
)
const account = computed(() => props.accounts.find((a) => a.key === key.value))
const check = computed(() => props.checks?.find((c) => c.key === key.value))

interface Line {
  item: string
  before: string
  here: string
  /** null: not answered yet; `none`: there is nothing to compare. */
  verdict: CheckRow['verdict'] | 'none' | null
}

const dash = computed(() => t('transfer.check.notKnown'))
const saidAs = (item: CheckRow['item'], value: string | null) => {
  if (!value) return dash.value
  if (item === 'timezone') return zoneText(value, new Date())
  return item === 'locale' ? languageText(value) : value
}

/** While the answer is on its way, the rows are there and only the right side is missing. */
const lines = computed<Line[]>(() => {
  const incoming = account.value
  if (!incoming) return []
  const now = check.value
  const signIn = arrives(incoming)
  const keyOnly = incoming.logins.every((l) => l.sign_in === 'key')
  const exitBefore = now?.exit_before ?? incoming.proxy?.exit ?? null
  const rows = now?.rows ?? [
    { item: 'timezone' as const, before: incoming.timezone, here: null, verdict: null },
    { item: 'locale' as const, before: incoming.locale, here: null, verdict: null },
  ]
  return [
    {
      item: 'exit',
      before: exitBefore ? [exitBefore.ip, placeText(exitBefore)].filter(Boolean).join(' · ') : incoming.proxy ? dash.value : t('transfer.check.directBefore'),
      here: !now
        ? ''
        : now.exit_here
          ? [now.exit_here.ip, placeText(now.exit_here)].filter(Boolean).join(' · ')
          : now.direct
            ? t('transfer.check.direct')
            : now.problem
              ? reasonText(now.problem)
              : dash.value,
      verdict: now ? now.exit_verdict : null,
    },
    ...rows.filter((r) => r.before || r.here).map((r) => ({ item: r.item, before: saidAs(r.item, r.before), here: now ? saidAs(r.item, r.here) : '', verdict: r.verdict })),
    {
      item: 'sign_in',
      before: t(keyOnly ? 'transfer.check.withKey' : 'transfer.check.signedIn'),
      here: t(`transfer.signIn.${signIn}`),
      verdict: signIn === 'needed' || signIn === 'some' ? 'none' : 'same',
    },
  ]
})

/** Nobody has looked at the account's environment yet, there or here. */
const unseen = computed(() => !!check.value?.rows.some((r) => !['timezone', 'locale'].includes(r.item) && !r.before && !r.here))

const note = computed(() => (props.checks ? noteOf(props.checks) : null))
const noteTexts = computed(() => {
  const { kind, check: about } = note.value ?? {}
  if (!kind) return null
  const reason = about?.problem ? reasonText(about.problem) : ''
  return { title: t(`transfer.check.note.${kind}`), hint: t(`transfer.check.note.${kind}Hint`, { reason }) }
})
</script>

<template>
  <RadioList v-model="way" class="ways" :label="t('transfer.check.proxy')" :options="ways" />
  <SelectField
    v-if="proxy !== 'own'"
    class="pick"
    hide-label
    :label="t('transfer.check.pick')"
    :model-value="proxy"
    :options="working.map((p) => ({ value: p.id, label: [p.name, placeText(p.exit)].filter(Boolean).join(' · ') }))"
    @update:model-value="(id) => emit('proxy', id)"
  />
  <SelectField
    v-if="accounts.length > 1"
    v-model="key"
    class="pick"
    :label="t('transfer.check.account')"
    :options="accounts.map((a) => ({ value: a.key, label: a.name }))"
  />

  <div v-if="note && noteTexts" class="note" :class="note.kind" role="status">
    <b>{{ noteTexts.title }}</b>
    <span class="tp-sub">{{ noteTexts.hint }}</span>
  </div>

  <table class="compare" :aria-busy="!checks || undefined">
    <thead>
      <tr>
        <td />
        <th scope="col">{{ t('transfer.check.before') }}</th>
        <th scope="col">{{ t('transfer.check.here') }}</th>
        <td />
      </tr>
    </thead>
    <tbody>
      <tr v-for="line in lines" :key="line.item">
        <th scope="row">{{ t(`transfer.check.item.${line.item}`) }}</th>
        <td>{{ line.before }}</td>
        <td>{{ line.here || '…' }}</td>
        <td class="verdict">
          <em v-if="line.verdict && line.verdict !== 'none'" :class="line.verdict">{{ t(`transfer.check.verdict.${line.verdict}`) }}</em>
          <Icon v-else-if="!line.verdict" name="refresh" :size="14" class="spin" />
        </td>
      </tr>
    </tbody>
  </table>
  <p v-if="unseen" class="tp-sub unseen">{{ t('transfer.check.unseen') }}</p>
</template>

<style scoped>
.ways,
.pick {
  margin-top: 14px;
}

.unseen {
  margin-top: 10px;
}

@media (min-width: 620px) {
  .ways :deep(.list) {
    grid-template-columns: 1fr 1fr;
  }
}

.compare {
  width: 100%;
  margin-top: 16px;
  border-collapse: collapse;
  font-size: 13px;
}

.compare th,
.compare td {
  padding: 9px 10px 9px 0;
  border-top: 1px solid var(--tp-border);
  text-align: left;
  vertical-align: top;
  overflow-wrap: break-word;
}

.compare thead th,
.compare thead td {
  border-top: 0;
  padding-top: 0;
  color: var(--tp-text-muted);
  font-weight: 500;
}

.compare tbody th {
  width: 24%;
  color: var(--tp-text-muted);
  font-weight: 500;
}

.verdict {
  width: 1%;
  padding-right: 0 !important;
  white-space: nowrap;
  text-align: right !important;
}

.verdict em {
  color: var(--tp-text-muted);
  font-style: normal;
}

.verdict .same {
  color: var(--tp-success);
}

.note {
  display: grid;
  gap: 3px;
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.note b {
  font-weight: 600;
}

.note.country b,
.note.proxy b {
  color: var(--tp-warning);
}
</style>
