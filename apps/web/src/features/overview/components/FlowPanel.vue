<script setup lang="ts">
import { computed, onScopeDispose, ref } from 'vue'

import { useLook } from '@/app/look'
import { FLOW } from '@/app/theme'
import { useAccounts, type Account } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import type { StateContext } from '@/features/accounts/state'
import { useVendors } from '@/features/accounts/vendors'
import type { Proxy } from '@/features/proxies/api'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'

import { minuteOf, type Now, type Source } from '../activity'
import type { Aim, FlowSource, FlowTarget } from '../flow/engine'
import { useFlow, type FlowView } from '../flow/useFlow'
import { rowOf, type Row } from '../rows'
import type { ActivityEvent } from '../useActivity'
import { useSourceLinks } from '../useSourceLinks'
import AccountLine from './AccountLine.vue'
import PoolLine from './PoolLine.vue'
import PrismGlass from './PrismGlass.vue'
import SourceRow from './SourceRow.vue'

/**
 * Who uses an account now, the prism that chooses, and the accounts with what they have left. The lines
 * say which way everything goes; light runs on them only while something really does.
 */
const props = defineProps<{
  now: Now
  /** The moment the numbers are shown for. */
  at: number
  sources: readonly Source[]
  rows: readonly Row[]
  proxies: ReadonlyMap<string, Proxy>
  context: StateContext
  /** Tokens of an account since midnight. */
  today: (account: Account) => number | undefined
}>()
const emit = defineEmits<{ act: [row: Row] }>()

const look = useLook()
const accounts = useAccounts()
const hex = useAccountColors()
const { iconOf, linkOf } = useSourceLinks()
const { providerName } = useVendors()

const root = ref<HTMLElement | null>(null)
const canvas = ref<HTMLCanvasElement | null>(null)
const highlight = ref<string | null>(null)

const base = computed(() => (look.dark ? FLOW.line.dark : FLOW.line.light))
const nameOf = (id: string | null | undefined) => (id ? accounts.byId.value.get(id)?.name : undefined)
const colorOf = (id: string | null | undefined) => {
  const account = id ? accounts.byId.value.get(id) : undefined
  return account ? hex(account.color) : base.value
}

const flowSources = computed(() =>
  props.sources.map((s): FlowSource => ({
    id: s.id,
    target: rowOf(props.rows, s)?.key ?? '',
    state: s.state,
    color: colorOf(s.account_id),
    tokens: minuteOf(props.now, props.at, s),
    // Official tools do not tell each request; the gateway does.
    repeats: s.kind === 'window',
    roams: s.kind === 'app',
  })),
)
const flowTargets = computed(() =>
  props.rows.map((row): FlowTarget =>
    row.kind === 'pool'
      ? { key: row.key, color: row.current ? hex(row.current.color) : base.value, resting: false }
      : { key: row.key, color: hex(row.account.color), resting: row.stuck || row.state.code === 'cooldown' },
  ),
)
const view = computed((): FlowView => ({
  sources: flowSources.value,
  targets: flowTargets.value,
  dark: look.dark,
  still: look.still,
  base: base.value,
  highlight: highlight.value,
}))
const { engine, wake } = useFlow(root, canvas, view)

// ---------------------------------------------------------------- what just happened, in words

const happened = ref('')
let quiet: ReturnType<typeof setTimeout> | undefined
function say(text: string) {
  happened.value = text
  clearTimeout(quiet)
  quiet = setTimeout(() => (happened.value = ''), 8000)
}
onScopeDispose(() => clearTimeout(quiet))

const caption = computed(() => {
  if (happened.value) return happened.value
  const named = props.sources.filter((s) => nameOf(s.account_id))
  const source = named.find((s) => s.state === 'busy') ?? named.find((s) => s.pool_id) ?? named[0]
  return source ? t('overview.caption.uses', { name: source.name, account: nameOf(source.account_id)! }) : ''
})

/** The row where a request of this source to this account ends: the account, or the pool it was taken from. */
function aimOf(sourceId: string, accountId: string | null | undefined): Aim | undefined {
  const source = props.sources.find((s) => s.id === sourceId)
  const account_id = accountId ?? source?.account_id ?? null
  const row = source && rowOf(props.rows, { account_id, pool_id: source.pool_id })
  return row && { target: row.key, color: colorOf(account_id) }
}

function hear(event: ActivityEvent) {
  const now = performance.now()
  const aim = 'account_id' in event ? aimOf(event.source_id, event.account_id) : undefined
  const id = ('request_id' in event && event.request_id) || undefined
  if (event.kind === 'activity.request' && aim) engine.request(event.source_id, aim, now, id)
  if (event.kind === 'activity.first_output' && aim) engine.firstOutput(event.source_id, aim, now, id)
  if (event.kind === 'activity.answer' && aim) {
    if (event.ok === false && !event.tokens?.total) engine.failed(event.source_id, aim, now, id)
    else engine.answer(event.source_id, aim, event.tokens?.total ?? 0, now, id)
  }
  if (event.kind === 'activity.rerouted') {
    const [from, to] = [nameOf(event.from_account_id), nameOf(event.to_account_id)]
    const [refused, next] = [aimOf(event.source_id, event.from_account_id), aimOf(event.source_id, event.to_account_id)]
    if (refused && next) engine.rerouted(event.source_id, refused.target, next, now, id)
    if (from && to) say(t('overview.caption.rerouted', { from, to, reason: reasonText(event.reason) }))
  }
  if (event.kind === 'activity.switched') {
    const [from, to] = [nameOf(event.from_account_id), nameOf(event.to_account_id)]
    const name = props.now.sources.find((s) => s.id === event.source_id)?.name
    if (name && from && to) say(t('overview.caption.switched', { name, from, to }))
  }
  wake()
}
defineExpose({ hear })

const point = (event: Event) => (highlight.value = (event.target as Element | null)?.closest<HTMLElement>('[data-flow]')?.dataset.flow ?? null)
</script>

<template>
  <div
    ref="root"
    class="flow"
    role="group"
    :aria-label="t('overview.flow')"
    @pointerover="point"
    @pointerleave="highlight = null"
    @focusin="point"
    @focusout="highlight = null"
  >
    <div class="sources">
      <SourceRow
        v-for="source in sources"
        :key="source.id"
        :source="source"
        :icon="iconOf(source)"
        :title="source.tool ? providerName(source.tool) : undefined"
        :tokens="minuteOf(now, at, source)"
        :to="linkOf(source)"
      />
      <slot v-if="!sources.length" name="nothing" />
      <slot name="moreSources" />
    </div>
    <div class="middle" aria-hidden="true">
      <canvas ref="canvas" />
      <i class="glow" />
      <PrismGlass class="prism" />
      <Transition name="caption" mode="out-in"><p :key="caption" class="caption">{{ caption }}</p></Transition>
    </div>
    <ul class="targets">
      <template v-for="row in rows" :key="row.key">
        <PoolLine v-if="row.kind === 'pool'" :row="row" :today="today" @act="emit('act', row)" />
        <AccountLine
          v-else
          :row="row"
          :color="hex(row.account.color)"
          :proxy="row.account.proxy_id ? proxies.get(row.account.proxy_id) : undefined"
          :context="context"
          :today="today(row.account)"
          @act="emit('act', row)"
        />
      </template>
      <slot name="more" />
    </ul>
  </div>
</template>

<style scoped>
.flow {
  display: grid;
  grid-template-columns: var(--flow-columns);
  flex: 8 1 236px;
  min-height: 236px;
  max-height: calc(var(--wished) * 1.15);
}

.sources,
.targets {
  display: flex;
  flex-direction: column;
  justify-content: center;
  margin: 0;
  padding: 0;
  list-style: none;
}

.middle {
  --x: 45%;

  position: relative;
  min-width: 0;
}

canvas {
  position: absolute;
  inset: 0;
  width: calc(100% + 12px);
  height: 100%;
}

.prism {
  position: absolute;
  top: 50%;
  left: var(--x);
  margin: -76px 0 0 -76px;
  scale: var(--prism-scale, 1);
  pointer-events: none;
}

.glow {
  position: absolute;
  top: 50%;
  left: var(--x);
  width: 230px;
  height: 230px;
  margin: -115px 0 0 -115px;
  border-radius: 50%;
  background: radial-gradient(closest-side, rgb(251 150 120 / 0.34), rgb(155 125 240 / 0.16) 52%, transparent);
  opacity: 0.35;
  pointer-events: none;
}

.caption {
  position: absolute;
  top: calc(50% + 66px * var(--prism-scale, 1));
  left: calc(var(--x) - 130px);
  width: 260px;
  color: var(--tp-text-muted);
  font-size: 12px;
  text-align: center;
  pointer-events: none;
}

.caption-enter-active,
.caption-leave-active {
  transition:
    opacity 0.22s,
    transform var(--tp-spring-time) var(--tp-spring);
}

.caption-enter-from,
.caption-leave-to {
  opacity: 0;
}

.caption-enter-from {
  transform: translateY(4px);
}

@container page (max-width: 43rem) {
  .flow {
    display: block;
    flex: none;
    min-height: 0;
    max-height: none;
  }

  .middle {
    display: none;
  }

  .sources {
    margin-bottom: 12px;
  }
}

@media (max-width: 760px) {
  .flow {
    display: block;
    flex: none;
    min-height: 0;
    max-height: none;
  }

  .middle {
    display: none;
  }

  .sources {
    margin-bottom: 12px;
  }
}
</style>
