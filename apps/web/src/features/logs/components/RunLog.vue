<script setup lang="ts">
import { computed, ref } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { dateTimeText, elapsedText, stampText } from '@/shared/lib/time'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useLogs, type Area, type Level, type LogFilter } from '../api'
import { areaOf, AREAS, eventText, groupActions, LEVEL_TONES, normalizeArea, normalizeLevel } from '../traces'
import { useLogActions } from '../useLogActions'

/** 运行: what happened lately, one row for each action, with what would help where something failed. */
defineProps<{ now: Date; current: string | null }>()
const emit = defineEmits<{ open: [traceId: string] }>()

const levelParam = useQueryParam<Level>('level')
const areaParam = useQueryParam<Area>('area')
const wordsParam = useQueryParam('q')
const refParam = useQueryParam('ref')

const level = computed<Level>({
  get: () => normalizeLevel(levelParam.value),
  set: (value) => (levelParam.value = value === 'info' ? null : value),
})
const area = computed<Area | ''>({
  get: () => normalizeArea(areaParam.value),
  set: (value) => (areaParam.value = value || null),
})
const words = computed<string>({
  get: () => wordsParam.value ?? '',
  set: (value) => (wordsParam.value = value.trim() ? value : null),
})
const live = ref(true)
const filter = computed<LogFilter>(() => ({
  level: level.value,
  area: area.value || undefined,
  ref: refParam.value || undefined,
  q: words.value.trim() || undefined,
}))
const logs = useLogs(filter, live)
const { fixOf } = useLogActions()

const rows = computed(() => groupActions(logs.data.value?.items ?? []).map((row) => ({ ...row, fix: fixOf(row.event) })))
/** How it went. Some events are their own reason; saying it twice tells nothing. */
function why({ event }: (typeof rows.value)[number]): string {
  const reason = reasonText(event.reason)
  if (reason) return reason === eventText(event) ? '' : reason
  return t(event.state === 'started' ? 'logs.running' : 'logs.done')
}
</script>

<template>
  <div class="bar">
    <SearchField v-model="words" :label="t('logs.search')" :placeholder="t('logs.search')" />
    <PillFilter
      v-model="level"
      :label="t('logs.level.name')"
      :options="[
        { value: 'info', label: t('common.all') },
        { value: 'warn', label: t('logs.level.warn') },
        { value: 'error', label: t('logs.level.error') },
      ]"
    />
    <PillFilter
      :model-value="area"
      :label="t('logs.area')"
      :options="Object.entries(AREAS).map(([value, a]) => ({ value: value as Area, label: t(a.label), icon: a.icon }))"
      compact
      @update:model-value="(value) => (area = area === value ? '' : value)"
    />
    <span v-if="refParam" class="ref-chip">
      <span class="tp-sub">{{ t('logs.filteredByRef') }}</span>
      <UiButton kind="link" size="s" @click="refParam = null">{{ t('logs.clearFilter') }}</UiButton>
    </span>
    <span class="tp-spacer" />
    <UiButton kind="link" :aria-pressed="live" @click="live = !live"><StatusDot :tone="live ? 'ok' : 'off'" /> {{ t(live ? 'logs.live' : 'logs.paused') }}</UiButton>
  </div>
  <AsyncState :query="logs" :what="t('nav.logs')">
    <EmptyState v-if="!rows.length" icon="check" good :title="t('logs.none')" />
    <div v-else class="tp-scroll tp-table-box">
      <table class="tp-table">
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.event.id"
            class="is-link"
            :class="{ 'is-current': !!row.traceId && row.traceId === current }"
            data-testid="log-row"
            @click="emit('open', row.traceId)"
          >
            <td class="time tp-sub tp-number cell-nowrap" :title="dateTimeText(row.event.at)">{{ stampText(row.event.at, now) }}</td>
            <td class="icon"><Tile :icon="areaOf(row.event.area).icon" size="s" :title="t(areaOf(row.event.area).label)" /></td>
            <td>
              <span class="what">
                <StatusDot :tone="row.event.state === 'started' ? 'busy' : LEVEL_TONES[row.level]" />
                <b class="tp-strong">{{ eventText(row.event) }}</b>
                <span v-if="row.count > 1" class="tp-tag">{{ t('logs.times', { count: row.count }) }}</span>
              </span>
              <span class="tp-sub">{{ why(row) }}</span>
            </td>
            <td class="col-low tp-sub tp-number cell-nowrap">{{ elapsedText(row.event.duration_ms) }}</td>
            <td class="cell-actions">
              <div @click.stop>
                <UiButton v-if="row.fix && row.level !== 'info'" size="s" @click="row.fix.run">{{ row.fix.label }}</UiButton>
                <IconButton icon="next" :label="t('logs.stepsOf', { what: eventText(row.event) })" @click="emit('open', row.traceId)" />
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </AsyncState>
</template>

<style scoped>
.bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0 8px;
}

.time {
  width: 84px;
}

.icon {
  width: 46px;
}

.what {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ref-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}
</style>
