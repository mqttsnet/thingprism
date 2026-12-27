<script setup lang="ts">
import { computed } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { dateTimeText, elapsedText } from '@/shared/lib/time'
import { useLast } from '@/shared/lib/useLast'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import Drawer from '@/shared/ui/Drawer.vue'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Icon from '@/shared/ui/Icon.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTrace, type LogEvent } from '../api'
import { areaOf, eventText, LEVEL_TONES, stepsOf, summaryOf } from '../traces'
import { useLogActions } from '../useLogActions'

/** One action from beginning to end: each step, how long it took, where it failed and what helps. */
const traceId = defineModel<string | null>('traceId', { required: true })
const open = computed({ get: () => !!traceId.value, set: (is) => is || (traceId.value = null) })
const shown = useLast(() => traceId.value ?? undefined)
const trace = useTrace(computed(() => shown.value ?? undefined))
const { fixOf, exportLogs } = useLogActions()

const events = computed(() => trace.data.value ?? [])
const summary = computed(() => summaryOf(events.value))
const steps = computed(() => stepsOf(events.value))
const fix = computed(() => summary.value && fixOf(summary.value))
const ICONS = { ok: 'check', failed: 'x', running: 'clock' }

/** What the step found: the reason it failed, else the facts it wrote down. */
function detailOf(event: LogEvent): string {
  const facts = Object.entries(event.detail).map(([key, value]) => {
    const text = typeof value === 'object' ? JSON.stringify(value) : String(value)
    // A note is a sentence already.
    return key === 'note' ? text : `${key} ${text}`
  })
  return [reasonText(event.reason), ...facts].filter(Boolean).join(' · ')
}

async function copy() {
  const lines = events.value.map((e) => [e.at, e.level, e.step ? `${e.code}/${e.step}` : e.code, e.state ?? '', e.reason?.code ?? '', eventText(e), detailOf(e)].filter(Boolean).join('  '))
  if (await copyText([`trace ${shown.value}`, ...lines].join('\n'))) toastDone(t('ui.copied', { name: t('logs.steps') }))
  else toastError(t('ui.copyBlocked'))
}
</script>

<template>
  <Drawer v-model:open="open" :title="summary ? eventText(summary) : t('nav.logs')">
    <template #icon><Tile :icon="summary ? areaOf(summary.area).icon : 'list'" /></template>
    <template #subtitle>
      <template v-if="summary"><StatusDot :tone="LEVEL_TONES[summary.level]" />{{ t(areaOf(summary.area).label) }} · {{ dateTimeText(summary.at) }}</template>
    </template>
    <AsyncState :query="trace" :what="t('nav.logs')">
      <Banner v-if="summary && (summary.reason || summary.hint)" class="reason">
        <b>{{ reasonText(summary.reason) || eventText(summary) }}</b>
        <span v-if="summary.hint" class="tp-sub">{{ reasonText(summary.hint) }}</span>
        <template v-if="fix" #action><UiButton size="s" @click="fix.run">{{ fix.label }}</UiButton></template>
      </Banner>
      <DrawerSection v-if="steps.length" :title="t('logs.steps')">
        <ol>
          <li v-for="step in steps" :key="step.key" :class="step.state">
            <span class="mark"><Icon :name="ICONS[step.state]" :size="14" /></span>
            <span class="words">
              <b>{{ eventText(step.event) }}</b>
              <span v-if="detailOf(step.event)" class="tp-sub">{{ detailOf(step.event) }}</span>
            </span>
            <span class="tp-sub tp-number cell-nowrap">{{ step.state === 'running' ? t('logs.running') : elapsedText(step.event.duration_ms) }}</span>
          </li>
        </ol>
      </DrawerSection>
      <p v-else class="tp-sub reason">{{ t('logs.noSteps') }}</p>
      <div class="foot">
        <UiButton icon="copy" @click="copy">{{ t('common.copy') }}</UiButton>
        <UiButton icon="up2" @click="exportLogs">{{ t('logs.export') }}</UiButton>
      </div>
    </AsyncState>
  </Drawer>
</template>

<style scoped>
.reason {
  margin-bottom: 22px;
}

li {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-height: 44px;
  padding-bottom: 12px;
}

/* The line that joins the steps. */
li:not(:last-child)::before {
  position: absolute;
  top: 24px;
  bottom: 0;
  left: 10.5px;
  width: 1px;
  background: var(--tp-border);
  content: '';
}

.mark {
  display: grid;
  flex: none;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: color-mix(in srgb, var(--tp-success) 14%, transparent);
  color: var(--tp-success);
}

.failed .mark {
  background: color-mix(in srgb, var(--tp-error) 14%, transparent);
  color: var(--tp-error);
}

.running .mark {
  background: var(--tp-soft);
  color: var(--tp-text-muted);
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
  word-break: break-word;
}

b {
  font-weight: 500;
}

.foot {
  display: flex;
  gap: 8px;
}
</style>
