<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import {
  ALL_DASHBOARD_METRICS,
  DEFAULT_OVERVIEW_METRICS,
  moveMetric,
  parseMetricList,
  reorderMetric,
  serializeMetricList,
  toggleMetric,
  type DashboardMetricId,
} from '../metrics'

/** Lightweight dashboard customizer: choose & drag-reorder the KPI cards. */
const open = defineModel<boolean>('open', { required: true })
const preferences = usePreferences()

const overviewSelected = computed(() => parseMetricList(preferences.overviewMetrics, DEFAULT_OVERVIEW_METRICS))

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

function reset() {
  preferences.overviewMetrics = serializeMetricList(DEFAULT_OVERVIEW_METRICS)
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t('overview.customize.title')"
    :description="t('overview.customize.description')"
    :width="700"
  >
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

    <template #footer>
      <div class="footer">
        <UiButton kind="link" @click="reset">{{ t('overview.customize.reset') }}</UiButton>
        <UiButton kind="primary" @click="open = false">{{ t('common.done') }}</UiButton>
      </div>
    </template>
  </Sheet>
</template>

<style scoped>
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

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}
</style>
