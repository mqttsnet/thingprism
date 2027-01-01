<script setup lang="ts">
import { computed, nextTick, onScopeDispose, ref, watch } from 'vue'

import { useLook } from '@/app/look'
import { FLOW } from '@/app/theme'
import { useAccounts, type Account } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { leadWindow, windowValue } from '@/features/accounts/quota'
import { stateText, type StateContext } from '@/features/accounts/state'
import { useVendors } from '@/features/accounts/vendors'
import type { Proxy } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { placeText } from '@/features/proxies/texts'
import { labelText, reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'

import { minuteOf, type Now, type Source } from '../activity'
import { buildDemoCues, buildDemoSetup, type DemoTarget } from '../flow/demo'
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
 * say which way everything goes; light runs on them only while something really does — or while the
 * user explicitly previews the refraction choreography.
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
const emit = defineEmits<{ act: [row: Row]; demoChange: [active: boolean] }>()

const look = useLook()
const accounts = useAccounts()
const hex = useAccountColors()
const { iconOf, linkOf } = useSourceLinks()
const { providerName } = useVendors()

const root = ref<HTMLElement | null>(null)
const canvas = ref<HTMLCanvasElement | null>(null)
const glow = ref<HTMLElement | null>(null)
const highlight = ref<string | null>(null)

const base = computed(() => (look.dark ? FLOW.line.dark : FLOW.line.light))
const nameOf = (id: string | null | undefined) => (id ? accounts.byId.value.get(id)?.name : undefined)
const colorOf = (id: string | null | undefined) => {
  const account = id ? accounts.byId.value.get(id) : undefined
  return account ? hex(account.color) : base.value
}

// ---------------------------------------------------------------- optional interactive Prism preview

const demoActive = ref(false)
const demoSources = ref<Source[]>([])
const demoTargets = ref<DemoTarget[]>([])
const demoTargetBySource = ref<Record<string, string>>({})
let demoTimers: ReturnType<typeof setTimeout>[] = []
let demoCycle = 0

function clearDemoTimers() {
  for (const timer of demoTimers) clearTimeout(timer)
  demoTimers = []
}

function stopDemo() {
  clearDemoTimers()
  if (!demoActive.value) return
  demoActive.value = false
  demoSources.value = []
  demoTargets.value = []
  demoTargetBySource.value = {}
  happened.value = ''
  emit('demoChange', false)
}

function scheduleDemoCycle() {
  clearDemoTimers()
  const targets = demoTargets.value
  if (!demoActive.value || !targets.length) return
  const { cues, durationMs } = buildDemoCues(targets.length, ++demoCycle)
  for (const cue of cues) {
    demoTimers.push(
      setTimeout(() => {
        if (!demoActive.value) return
        const nowMs = performance.now()
        const { action } = cue
        const src = demoSources.value.find((s) => s.id === action.sourceId)
        if (!src) return
        if (action.kind === 'request') {
          const target = targets[action.targetIndex]
          if (!target) return
          engine.request(action.sourceId, { target: target.key, color: target.color }, nowMs, action.requestId)
          if (action.caption === 'uses') {
            say(t('overview.demo.uses', { name: src.name, account: target.name }), 3200)
          }
          wake()
        } else if (action.kind === 'first_output') {
          const target = targets[action.targetIndex]
          if (!target) return
          engine.firstOutput(action.sourceId, { target: target.key, color: target.color }, nowMs, action.requestId)
          wake()
        } else if (action.kind === 'answer') {
          const target = targets[action.targetIndex]
          if (!target) return
          engine.answer(action.sourceId, { target: target.key, color: target.color }, action.tokens, nowMs, action.requestId)
          wake()
        } else if (action.kind === 'reroute') {
          const from = targets[action.fromIndex]
          const to = targets[action.toIndex]
          if (!from || !to) return
          engine.rerouted(action.sourceId, from.key, { target: to.key, color: to.color }, nowMs, action.requestId)
          say(t('overview.demo.rerouted', { from: from.name, to: to.name }), 3400)
          wake()
        } else if (action.kind === 'switch') {
          const from = targets[action.fromIndex]
          const to = targets[action.toIndex]
          if (!from || !to) return
          demoTargetBySource.value = { ...demoTargetBySource.value, [action.sourceId]: to.key }
          demoSources.value = demoSources.value.map((s) =>
            s.id === action.sourceId ? { ...s, account_id: to.accountId, pool_id: to.poolId } : s,
          )
          say(t('overview.demo.switched', { name: src.name, from: from.name, to: to.name }), 3200)
        }
      }, cue.atMs),
    )
  }
  demoTimers.push(setTimeout(() => scheduleDemoCycle(), durationMs))
}

function startDemo() {
  if (look.still || props.sources.length > 0 || !props.rows.length) return
  const setup = buildDemoSetup(
    props.rows,
    {
      work: t('overview.demo.work'),
      gateway: t('overview.demo.gateway'),
      chat: t('overview.demo.chat'),
    },
    (color) => (color ? hex(color) : base.value),
  )
  if (!setup) return
  clearDemoTimers()
  demoTargets.value = setup.targets
  demoSources.value = setup.sources
  demoTargetBySource.value = Object.fromEntries(
    setup.sources.map((s, idx) => [s.id, setup.targets[Math.min(idx, setup.targets.length - 1)]!.key]),
  )
  demoActive.value = true
  emit('demoChange', true)
  void nextTick(() => scheduleDemoCycle())
}

// Live workspace activity or reduced motion always takes priority over preview mode.
watch(
  () => [props.sources.length, look.still] as const,
  ([liveCount, still]) => {
    if (demoActive.value && (liveCount > 0 || still)) stopDemo()
  },
)
watch(
  () => props.rows.map((r) => r.key).join(','),
  () => {
    if (demoActive.value) stopDemo()
  },
)
onScopeDispose(() => clearDemoTimers())

const shownList = computed(() => (demoActive.value ? demoSources.value : props.sources))

const flowSources = computed(() =>
  shownList.value.map((s): FlowSource => {
    const isDemo = s.id.startsWith('demo:')
    const demoKey = isDemo ? demoTargetBySource.value[s.id] : undefined
    const demoTarget = demoKey ? demoTargets.value.find((d) => d.key === demoKey) : undefined
    return {
      id: s.id,
      target: demoKey ?? rowOf(props.rows, s)?.key ?? '',
      state: s.state,
      color: demoTarget?.color ?? colorOf(s.account_id),
      tokens: isDemo ? (s.minute?.[0]?.tokens ?? 0) : minuteOf(props.now, props.at, s),
      // Official tools do not tell each request; the gateway and preview choreography do.
      repeats: !isDemo && s.kind === 'window',
      roams: s.kind === 'app',
    }
  }),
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
const { engine, wake, pulse } = useFlow(root, canvas, view, glow)

// ---------------------------------------------------------------- what just happened, in words

const happened = ref('')
let quiet: ReturnType<typeof setTimeout> | undefined
function say(text: string, duration = 8000) {
  happened.value = text
  clearTimeout(quiet)
  quiet = setTimeout(() => (happened.value = ''), duration)
}
onScopeDispose(() => clearTimeout(quiet))

const hoverCaption = computed(() => {
  const key = highlight.value
  if (!key) return ''
  const source = shownList.value.find((s) => s.id === key)
  if (source) {
    const targetKey = demoTargetBySource.value[source.id] ?? rowOf(props.rows, source)?.key
    const row = props.rows.find((r) => r.key === targetKey)
    const targetName = nameOf(source.account_id) ?? (row?.kind === 'pool' ? row.pool.name : row?.account.name)
    return targetName ? t('overview.caption.uses', { name: labelText(source.name), account: targetName }) : ''
  }
  const row = props.rows.find((r) => r.key === key)
  if (!row) return ''
  if (row.kind === 'pool') {
    const parts = [row.pool.name]
    if (row.current) parts.push(t('overview.uses', { name: row.current.name }))
    else parts.push(t('overview.poolSize', { count: row.pool.members.length }))
    if (row.pool.remaining !== null) parts.push(`${row.pool.remaining}%`)
    return parts.join(' · ')
  }
  const { account, state, stuck } = row
  const parts = [account.name]
  if (stuck || state.code === 'cooldown') {
    parts.push(stateText(state, account))
  } else {
    const lead = leadWindow(account)
    const quota = lead ? windowValue(lead) : ''
    if (quota) parts.push(t('overview.caption.remaining', { value: quota }))
    else parts.push(stateText(state, account))
    const proxy = account.proxy_id ? props.proxies.get(account.proxy_id) : undefined
    const place = proxy ? placeText(exitOf(proxy)) || proxy.name : ''
    if (place) parts.push(t('overview.exit', { place }))
  }
  return parts.join(' · ')
})

const caption = computed(() => {
  if (happened.value) return happened.value
  if (hoverCaption.value) return hoverCaption.value
  const named = shownList.value.filter((s) => nameOf(s.account_id))
  const source = named.find((s) => s.state === 'busy') ?? named.find((s) => s.pool_id) ?? named[0]
  return source ? t('overview.caption.uses', { name: labelText(source.name), account: nameOf(source.account_id)! }) : ''
})

/** The row where a request of this source to this account ends: the account, or the pool it was taken from. */
function aimOf(sourceId: string, accountId: string | null | undefined): Aim | undefined {
  const source = props.sources.find((s) => s.id === sourceId)
  const account_id = accountId ?? source?.account_id ?? null
  const row = source && rowOf(props.rows, { account_id, pool_id: source.pool_id })
  return row && { target: row.key, color: colorOf(account_id) }
}

function hear(event: ActivityEvent) {
  if (demoActive.value) stopDemo()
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

defineExpose({ hear, pulse, startDemo, stopDemo, demoActive })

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
        v-for="source in shownList"
        :key="source.id"
        :source="source"
        :icon="iconOf(source)"
        :title="source.id.startsWith('demo:') ? undefined : source.tool ? providerName(source.tool) : undefined"
        :tokens="source.id.startsWith('demo:') ? (source.minute?.[0]?.tokens ?? 0) : minuteOf(now, at, source)"
        :to="source.id.startsWith('demo:') ? undefined : linkOf(source)"
      />
      <slot v-if="!shownList.length" name="nothing" />
      <slot v-if="!demoActive" name="moreSources" />
    </div>
    <div class="middle" aria-hidden="true">
      <canvas ref="canvas" />
      <i ref="glow" class="glow" />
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
  flex: 8 1 280px;
  min-height: 280px;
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
  opacity: 0.16;
  transition: opacity 0.6s;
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
