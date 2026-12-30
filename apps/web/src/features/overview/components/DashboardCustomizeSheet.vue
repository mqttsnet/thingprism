<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import {
  ALL_DASHBOARD_METRICS,
  DEFAULT_FLOATING_METRICS,
  DEFAULT_OVERVIEW_METRICS,
  FLOATING_DASHBOARD_METRICS,
  MAX_FLOATING_METRICS,
  moveMetric,
  parseMetricList,
  reorderMetric,
  serializeMetricList,
  toggleMetric,
  type DashboardMetricId,
  type FloatingCorner,
} from '../metrics'

/** Lightweight dashboard customizer: choose & drag-reorder KPI cards, and configure floating HUD position & metrics. */
const open = defineModel<boolean>('open', { required: true })
const preferences = usePreferences()
const floatingAllowed = new Set<string>(FLOATING_DASHBOARD_METRICS.map((m) => m.id))

const overviewSelected = computed(() => parseMetricList(preferences.overviewMetrics, DEFAULT_OVERVIEW_METRICS))
const floatingSelected = computed(() =>
  parseMetricList(preferences.floatingMetrics, DEFAULT_FLOATING_METRICS, MAX_FLOATING_METRICS, floatingAllowed),
)
const corner = computed<FloatingCorner | null>({
  get: () => preferences.floatingMetricsCorner,
  set: (v) => v && (preferences.floatingMetricsCorner = v),
})

const draggedId = ref<DashboardMetricId | null>(null)
const dragOverId = ref<DashboardMetricId | null>(null)

const orderedMetrics = computed(() => {
  const active = overviewSelected.value
    .map((id) => ALL_DASHBOARD_METRICS.find((m) => m.id === id))
    .filter((m): m is (typeof ALL_DASHBOARD_METRICS)[number] => Boolean(m))
  const inactive = ALL_DASHBOARD_METRICS.filter((m) => !overviewSelected.value.includes(m.id))
  return [...active, ...inactive]
})

function onToggleOverview(id: DashboardMetricId) {
  preferences.overviewMetrics = serializeMetricList(toggleMetric(overviewSelected.value, id))
}

function onMoveOverview(id: DashboardMetricId, delta: -1 | 1) {
  preferences.overviewMetrics = serializeMetricList(moveMetric(overviewSelected.value, id, delta))
}

function onDragStart(id: DashboardMetricId) {
  if (!overviewSelected.value.includes(id)) return
  draggedId.value = id
}

function onDragOver(event: DragEvent, id: DashboardMetricId) {
  if (!draggedId.value || !overviewSelected.value.includes(id)) return
  event.preventDefault()
  dragOverId.value = id
}

function onDrop(id: DashboardMetricId) {
  if (draggedId.value && overviewSelected.value.includes(id)) {
    preferences.overviewMetrics = serializeMetricList(reorderMetric(overviewSelected.value, draggedId.value, id))
  }
  draggedId.value = null
  dragOverId.value = null
}

function onDragEnd() {
  draggedId.value = null
  dragOverId.value = null
}

function onToggleFloating(id: DashboardMetricId) {
  preferences.floatingMetrics = serializeMetricList(
    toggleMetric(floatingSelected.value, id, MAX_FLOATING_METRICS),
  )
}

function floatingDisabled(id: DashboardMetricId): boolean {
  const active = floatingSelected.value.includes(id)
  return (!active && floatingSelected.value.length >= MAX_FLOATING_METRICS) || (active && floatingSelected.value.length <= 1)
}

function reset() {
  preferences.overviewMetrics = serializeMetricList(DEFAULT_OVERVIEW_METRICS)
  preferences.floatingMetrics = serializeMetricList(DEFAULT_FLOATING_METRICS)
  preferences.floatingMetricsEnabled = true
  preferences.floatingMetricsCollapsed = false
  preferences.floatingMetricsCorner = 'br'
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t('overview.customize.title')"
    :description="t('overview.customize.description')"
    :width="700"
  >
    <section class="group">
      <h3>{{ t('overview.customize.cardsTitle') }}</h3>
      <p class="tp-sub hint">{{ t('overview.customize.cardsHint') }}</p>
      <ul class="rows">
        <li
          v-for="metric in orderedMetrics"
          :key="metric.id"
          class="row"
          :class="{
            draggable: overviewSelected.includes(metric.id),
            over: dragOverId === metric.id && draggedId !== metric.id,
          }"
          :draggable="overviewSelected.includes(metric.id)"
          @dragstart="onDragStart(metric.id)"
          @dragover="onDragOver($event, metric.id)"
          @drop="onDrop(metric.id)"
          @dragend="onDragEnd"
        >
          <span v-if="overviewSelected.includes(metric.id)" class="grip" :title="t('overview.customize.dragHint')">
            <Icon name="grip" :size="14" />
          </span>
          <span class="badge" :class="`tone-${metric.tone}`">
            <Icon :name="metric.icon" :size="15" />
          </span>
          <b class="name">{{ t(metric.labelKey) }}</b>
          <div v-if="overviewSelected.includes(metric.id)" class="order">
            <IconButton
              icon="up"
              :size="14"
              :label="t('overview.customize.moveUp')"
              :disabled="overviewSelected.indexOf(metric.id) === 0"
              @click="onMoveOverview(metric.id, -1)"
            />
            <IconButton
              icon="down"
              :size="14"
              :label="t('overview.customize.moveDown')"
              :disabled="overviewSelected.indexOf(metric.id) === overviewSelected.length - 1"
              @click="onMoveOverview(metric.id, 1)"
            />
          </div>
          <UiSwitch
            :model-value="overviewSelected.includes(metric.id)"
            :label="t(metric.labelKey)"
            :disabled="overviewSelected.includes(metric.id) && overviewSelected.length <= 1"
            @update:model-value="onToggleOverview(metric.id)"
          />
        </li>
      </ul>
    </section>

    <section class="group">
      <h3>{{ t('overview.customize.floatingTitle') }}</h3>
      <SettingRow
        :title="t('overview.customize.floatingSwitch')"
        :description="t('overview.customize.floatingHint')"
        dense
      >
        <UiSwitch v-model="preferences.floatingMetricsEnabled" :label="t('overview.customize.floatingSwitch')" />
      </SettingRow>

      <div v-if="preferences.floatingMetricsEnabled" class="chips-block">
        <SettingRow :title="t('overview.customize.corner')" dense>
          <Segmented
            v-model="corner"
            :label="t('overview.customize.corner')"
            :options="[
              { value: 'br', label: t('overview.customize.corners.br') },
              { value: 'bl', label: t('overview.customize.corners.bl') },
              { value: 'tr', label: t('overview.customize.corners.tr') },
              { value: 'tl', label: t('overview.customize.corners.tl') },
            ]"
          />
        </SettingRow>
        <p class="tp-sub hint pick-hint">{{ t('overview.customize.floatingPick', { max: MAX_FLOATING_METRICS }) }}</p>
        <div class="chips">
          <button
            v-for="metric in FLOATING_DASHBOARD_METRICS"
            :key="metric.id"
            type="button"
            class="chip"
            :class="{ on: floatingSelected.includes(metric.id) }"
            :aria-pressed="floatingSelected.includes(metric.id)"
            :disabled="floatingDisabled(metric.id)"
            @click="onToggleFloating(metric.id)"
          >
            <Icon :name="metric.icon" :size="14" />
            <span>{{ t(metric.labelKey) }}</span>
            <Icon v-if="floatingSelected.includes(metric.id)" name="check" :size="12" />
          </button>
        </div>
      </div>
    </section>

    <template #footer>
      <div class="footer">
        <UiButton kind="link" @click="reset">{{ t('overview.customize.reset') }}</UiButton>
        <UiButton kind="primary" @click="open = false">{{ t('common.done') }}</UiButton>
      </div>
    </template>
  </Sheet>
</template>

<style scoped>
.group + .group {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--tp-border);
}

h3 {
  margin: 0 0 4px;
  font-size: 13.5px;
  font-weight: 640;
}

.hint {
  margin-bottom: 10px;
  font-size: 12.5px;
}

.pick-hint {
  margin-top: 10px;
}

.rows {
  display: grid;
  gap: 6px;
}

.row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  transition: border-color 0.14s, background-color 0.14s;
}

.row.draggable {
  cursor: grab;
}

.row.draggable:active {
  cursor: grabbing;
}

.row.over {
  border-color: var(--tp-secondary);
  background: color-mix(in srgb, var(--tp-secondary) 8%, var(--tp-surface));
}

.grip {
  display: grid;
  flex: none;
  place-items: center;
  color: var(--tp-text-faint);
}

.badge {
  display: grid;
  flex: none;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: var(--tp-radius-s);
}

.tone-success {
  background: color-mix(in srgb, var(--tp-success) 14%, transparent);
  color: var(--tp-success);
}

.tone-primary {
  background: color-mix(in srgb, var(--tp-primary) 16%, transparent);
  color: var(--tp-primary);
}

.tone-info {
  background: color-mix(in srgb, var(--tp-info) 14%, transparent);
  color: var(--tp-info);
}

.tone-secondary {
  background: color-mix(in srgb, var(--tp-secondary) 14%, transparent);
  color: var(--tp-secondary);
}

.name {
  flex: 1;
  min-width: 0;
  font-size: 13.5px;
  font-weight: 550;
}

.order {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.chips-block {
  margin-top: 8px;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 11px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 12.5px;
  cursor: pointer;
  transition:
    border-color 0.14s,
    background-color 0.14s,
    color 0.14s;
}

.chip.on {
  border-color: color-mix(in srgb, var(--tp-secondary) 48%, transparent);
  background: color-mix(in srgb, var(--tp-secondary) 12%, transparent);
  color: var(--tp-text);
  font-weight: 550;
}

.chip:disabled {
  opacity: 0.45;
  cursor: default;
}

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}
</style>
