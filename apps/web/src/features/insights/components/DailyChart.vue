<script setup lang="ts">
import { NButton, NDataTable } from 'naive-ui'
import { computed, ref } from 'vue'

import { periodDays, type DayCount } from '../api'

/**
 * Published posts per day: one series, so one colour and no legend. Each column is focusable and
 * its tooltip lists the platforms; the same numbers are available as a table.
 */
const props = defineProps<{ days: number; counts: DayCount[]; platformName: (id: string) => string }>()

const asTable = ref(false)
const hovered = ref<number | null>(null)

const columns = computed(() =>
  periodDays(props.days).map((day) => {
    const parts = props.counts.filter((c) => c.day === day)
    return {
      day,
      total: parts.reduce((sum, c) => sum + c.published, 0),
      parts: parts.map((c) => ({ platform: props.platformName(c.platform), published: c.published })),
    }
  }),
)
const peak = computed(() => Math.max(1, ...columns.value.map((c) => c.total)))
/** A round, even top for the scale (2, 4, 10, 20, 40, 100 …), so its middle is a whole number too. */
const top = computed(() => {
  for (let step = 1; ; step *= 10) {
    const found = [2, 4, 10].map((m) => m * step).find((v) => v >= peak.value)
    if (found) return found
  }
})
const total = computed(() => columns.value.reduce((sum, c) => sum + c.total, 0))
const labelEvery = computed(() => (props.days <= 7 ? 1 : props.days <= 31 ? 5 : 15))

/** Tooltips near the edges open inward so they stay inside the card. */
function anchor(i: number) {
  const n = columns.value.length
  return i < n / 4 ? 'from-left' : i >= (n * 3) / 4 ? 'from-right' : ''
}
function short(day: string) {
  const [, m, d] = day.split('-')
  return `${Number(m)}/${Number(d)}`
}
function describe(c: (typeof columns.value)[number]) {
  const detail = c.parts.map((p) => `${p.platform} ${p.published}`).join('，')
  return `${short(c.day)}：发出 ${c.total} 条${detail ? `（${detail}）` : ''}`
}

const tableColumns = [
  { title: '日期', key: 'day' },
  { title: '发出', key: 'total', align: 'right' as const },
  { title: '按平台', key: 'detail' },
]
const tableRows = computed(() =>
  columns.value
    .filter((c) => c.total)
    .map((c) => ({ day: c.day, total: c.total, detail: c.parts.map((p) => `${p.platform} ${p.published}`).join('，') })),
)
</script>

<template>
  <section class="chart" data-testid="daily-chart">
    <header class="head">
      <div>
        <h2>每天发出</h2>
        <p class="tp-muted">平台确认发布、送审和成员确认的都算，共 {{ total }} 条。</p>
      </div>
      <NButton size="small" quaternary @click="asTable = !asTable">{{ asTable ? '看图' : '看表格' }}</NButton>
    </header>

    <NDataTable v-if="asTable" size="small" :columns="tableColumns" :data="tableRows" :bordered="false" />
    <div v-else class="plot" role="list" :aria-label="`每天发出的条数，共 ${total} 条`">
      <div class="scale" aria-hidden="true">
        <span>{{ top }}</span>
        <span>{{ top / 2 }}</span>
        <span>0</span>
      </div>
      <div class="area">
        <div class="grid" aria-hidden="true"><i /><i /><i /></div>
        <div class="columns" :style="{ gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))` }">
          <div
            v-for="(c, i) in columns"
            :key="c.day"
            class="column"
            role="listitem"
            tabindex="0"
            :aria-label="describe(c)"
            @pointerenter="hovered = i"
            @pointerleave="hovered = null"
            @focus="hovered = i"
            @blur="hovered = null"
          >
            <span v-if="c.total" class="bar" :style="{ height: `${(c.total / top) * 100}%` }" />
            <span v-if="i % labelEvery === 0 || i === columns.length - 1" class="tick" aria-hidden="true">{{ short(c.day) }}</span>
            <div v-if="hovered === i" class="tip" :class="anchor(i)" role="tooltip">
              <strong>{{ c.total }} 条</strong>
              <span class="tp-muted">{{ c.day }}</span>
              <span v-for="p in c.parts" :key="p.platform" class="tip-row">
                <i class="key" />
                <strong>{{ p.published }}</strong>
                {{ p.platform }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.chart {
  padding: 14px 16px 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

h2 {
  margin: 0;
  font-size: 15px;
}

.head p {
  margin: 2px 0 0;
  font-size: 12px;
}

.plot {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 8px;
  height: 180px;
  padding-bottom: 20px;
}

.scale {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  margin: -7px 0;
  color: var(--tp-text-muted);
  font-size: 11px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.area {
  position: relative;
}

.grid {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  pointer-events: none;
}

.grid i {
  border-top: 1px solid var(--tp-border);
}

.columns {
  position: absolute;
  inset: 0;
  display: grid;
  gap: 2px;
}

.column {
  position: relative;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  outline: none;
}

.column:hover,
.column:focus-visible {
  background: var(--tp-secondary-soft);
}

.bar {
  width: min(100%, 24px);
  min-height: 3px;
  border-radius: 4px 4px 0 0;
  background: var(--tp-secondary);
}

.tick {
  position: absolute;
  top: 100%;
  margin-top: 4px;
  color: var(--tp-text-muted);
  font-size: 11px;
  white-space: nowrap;
}

.tip {
  position: absolute;
  bottom: calc(100% + 6px);
  left: 50%;
  z-index: 2;
  display: grid;
  gap: 2px;
  min-width: 120px;
  padding: 8px 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  color: var(--tp-text);
  font-size: 12px;
  white-space: nowrap;
  transform: translateX(-50%);
  pointer-events: none;
}

.tip.from-left {
  left: 0;
  transform: none;
}

.tip.from-right {
  right: 0;
  left: auto;
  transform: none;
}

.tip-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.key {
  width: 10px;
  border-top: 2px solid var(--tp-secondary);
}
</style>
