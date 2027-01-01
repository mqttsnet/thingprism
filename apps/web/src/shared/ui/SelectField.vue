<script setup lang="ts">
import { computed, nextTick, ref, toRef, useId, watch } from 'vue'

import { t } from '../i18n/text'
import Flag from './Flag.vue'
import Icon from './Icon.vue'
import { useOverlay } from './overlays'
import StatusDot, { type Tone } from './StatusDot.vue'
import { usePresence } from './usePresence'

/**
 * Adaptive, searchable select control that shows long option text in full without clipping,
 * supports keyboard navigation, and floats cleanly above sheets and drawers.
 */
export interface SelectOption {
  value: string
  label: string
  hint?: string
  icon?: string
  /** A country, whose flag stands in front. */
  flag?: string
  /** How it is doing, at the end of the row: a colour and the words for it. */
  tone?: Tone
  note?: string
  disabled?: boolean
  /** A heading above the first of several that belong together. */
  group?: string
}

const SEARCH_THRESHOLD = 8
const EDGE = 12
const GAP = 6

const props = defineProps<{
  label: string
  hideLabel?: boolean
  options: readonly SelectOption[]
  empty?: string
  hint?: string
  disabled?: boolean
  searchable?: boolean
}>()
const model = defineModel<string>({ required: true })

const id = useId()
const listboxId = useId()
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const searchInput = ref<HTMLInputElement | null>(null)
const open = ref(false)
const query = ref('')
const activeIndex = ref(0)
const placement = ref({ left: 0, top: 0, minWidth: 240, maxHeight: 320, up: false })

const { mounted, shown } = usePresence(toRef(() => open.value))

const isDisabled = computed(() => props.disabled || props.options.length === 0)
const selected = computed(() => props.options.find((o) => o.value === model.value))
const displayLabel = computed(() => selected.value?.label ?? (props.options.length === 0 ? (props.empty ?? t('ui.nothingToChoose')) : model.value || (props.empty ?? t('ui.nothingToChoose'))))
const showSearch = computed(() => props.searchable || props.options.length >= SEARCH_THRESHOLD)

const filtered = computed(() => {
  const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return props.options
  return props.options.filter((o) => {
    const hay = `${o.label} ${o.hint ?? ''} ${o.note ?? ''} ${o.value}`.toLowerCase()
    return words.every((w) => hay.includes(w))
  })
})

watch(filtered, (list) => {
  const idx = list.findIndex((o) => o.value === model.value && !o.disabled)
  activeIndex.value = idx >= 0 ? idx : Math.max(0, list.findIndex((o) => !o.disabled))
})

function place() {
  const el = trigger.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const vw = window.innerWidth
  const vh = window.innerHeight
  const minWidth = Math.min(Math.max(rect.width, 240), vw - EDGE * 2)
  const measuredWidth = Math.min(Math.max(panel.value?.offsetWidth ?? minWidth, minWidth), Math.min(560, vw - EDGE * 2))
  const spaceBelow = vh - rect.bottom - GAP - EDGE
  const spaceAbove = rect.top - GAP - EDGE
  const up = spaceBelow < 220 && spaceAbove > spaceBelow
  const maxHeight = Math.max(140, Math.min(360, up ? spaceAbove : spaceBelow))
  const panelHeight = Math.min(panel.value?.offsetHeight ?? maxHeight, maxHeight)
  const left = Math.max(EDGE, Math.min(rect.left, vw - measuredWidth - EDGE))
  const top = up ? Math.max(EDGE, rect.top - panelHeight - GAP) : rect.bottom + GAP
  placement.value = { left, top, minWidth, maxHeight, up }
}

function openMenu() {
  if (isDisabled.value) return
  query.value = ''
  const idx = props.options.findIndex((o) => o.value === model.value && !o.disabled)
  activeIndex.value = idx >= 0 ? idx : Math.max(0, props.options.findIndex((o) => !o.disabled))
  open.value = true
  void nextTick(() => {
    place()
    if (showSearch.value && !matchMedia('(pointer: coarse)').matches) {
      searchInput.value?.focus({ preventScroll: true })
    } else {
      panel.value?.focus({ preventScroll: true })
    }
    scrollActiveIntoView()
  })
}

function close() {
  if (!open.value) return
  open.value = false
  trigger.value?.focus({ preventScroll: true })
}

function toggle() {
  if (open.value) close()
  else openMenu()
}

function choose(option: SelectOption) {
  if (option.disabled) return
  model.value = option.value
  close()
}

function move(delta: number) {
  const list = filtered.value
  if (!list.length) return
  let next = activeIndex.value
  for (let i = 0; i < list.length; i++) {
    next = (next + delta + list.length) % list.length
    if (!list[next]?.disabled) {
      activeIndex.value = next
      scrollActiveIntoView()
      return
    }
  }
}

function scrollActiveIntoView() {
  void nextTick(() => {
    const row = panel.value?.querySelectorAll<HTMLElement>('[role="option"]')[activeIndex.value]
    row?.scrollIntoView?.({ block: 'nearest' })
  })
}

function onTriggerKey(event: KeyboardEvent) {
  if (isDisabled.value) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp' || event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    openMenu()
  }
}

function onPanelKey(event: KeyboardEvent) {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    move(1)
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    move(-1)
  } else if (event.key === 'Home') {
    event.preventDefault()
    const first = filtered.value.findIndex((o) => !o.disabled)
    if (first >= 0) {
      activeIndex.value = first
      scrollActiveIntoView()
    }
  } else if (event.key === 'End') {
    event.preventDefault()
    for (let i = filtered.value.length - 1; i >= 0; i--) {
      if (!filtered.value[i]?.disabled) {
        activeIndex.value = i
        scrollActiveIntoView()
        break
      }
    }
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const option = filtered.value[activeIndex.value]
    if (option && !option.disabled) choose(option)
  } else if (event.key === 'Tab') {
    close()
  }
}

useOverlay(open, close)
</script>

<template>
  <div class="field" :class="{ bare: hideLabel }">
    <label :for="id" :class="{ 'tp-visually-hidden': hideLabel }">{{ label }}</label>
    <button
      :id="id"
      ref="trigger"
      type="button"
      class="trigger"
      :class="{ open, empty: options.length === 0 }"
      :disabled="isDisabled"
      :title="displayLabel"
      role="combobox"
      aria-haspopup="listbox"
      :aria-expanded="open"
      :aria-controls="listboxId"
      @click="toggle"
      @keydown="onTriggerKey"
    >
      <Flag v-if="selected?.flag" :country="selected.flag" size="xs" />
      <Icon v-else-if="selected?.icon" :name="selected.icon" :size="15" class="lead" />
      <span class="trigger-text">{{ displayLabel }}</span>
      <span v-if="selected?.note" class="note"><StatusDot v-if="selected.tone" :tone="selected.tone" />{{ selected.note }}</span>
      <Icon name="down" :size="14" class="chevron" />
    </button>
    <p v-if="hint" class="tp-sub">{{ hint }}</p>

    <Teleport to="body">
      <div v-if="mounted" class="backdrop" :inert="!open" @pointerdown.self.prevent="close">
        <div
          ref="panel"
          class="panel tp-pop"
          :class="{ shown, up: placement.up }"
          tabindex="-1"
          :style="{
            left: `${placement.left}px`,
            top: `${placement.top}px`,
            minWidth: `${placement.minWidth}px`,
            maxHeight: `${placement.maxHeight}px`,
          }"
          @keydown="onPanelKey"
        >
          <div v-if="showSearch" class="search-wrap">
            <Icon name="search" :size="14" class="search-icon" />
            <input
              ref="searchInput"
              v-model="query"
              type="search"
              class="search-input"
              :placeholder="t('ui.searchOptions')"
              :aria-label="t('ui.searchOptions')"
            />
          </div>
          <ul :id="listboxId" class="list" role="listbox" :aria-label="label">
            <li v-if="!filtered.length" class="no-match">{{ t('ui.noMatchingOptions') }}</li>
            <li v-for="(option, index) in filtered" :key="option.value" role="none">
              <p v-if="option.group && option.group !== filtered[index - 1]?.group" class="group">{{ option.group }}</p>
              <button
                type="button"
                role="option"
                class="opt"
                :class="{ active: index === activeIndex, chosen: option.value === model }"
                :aria-selected="option.value === model"
                :disabled="option.disabled"
                @mouseenter="activeIndex = index"
                @click="choose(option)"
              >
                <Flag v-if="option.flag" :country="option.flag" />
                <Icon v-else-if="option.icon" :name="option.icon" :size="16" class="lead" />
                <span class="opt-body">
                  <span class="opt-label">{{ option.label }}</span>
                  <span v-if="option.hint" class="opt-hint">{{ option.hint }}</span>
                </span>
                <span v-if="option.note" class="note"><StatusDot v-if="option.tone" :tone="option.tone" />{{ option.note }}</span>
                <Icon v-if="option.value === model" name="check" :size="15" class="opt-check" />
              </button>
            </li>
          </ul>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.field {
  min-width: 0;
  margin-top: 14px;
}

label {
  display: block;
  margin-bottom: 5px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

/* Beside other controls, not below them. */
.bare {
  margin-top: 0;
}

.trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-width: 0;
  min-height: 40px;
  padding: 6px 11px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  color: var(--tp-text);
  font-size: 13.5px;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.14s,
    background-color 0.14s,
    box-shadow 0.14s;
}

.trigger:hover:not(:disabled) {
  border-color: var(--tp-text-faint);
}

.trigger:focus-visible,
.trigger.open {
  border-color: var(--tp-focus);
  box-shadow: 0 0 0 1px var(--tp-focus);
  background: var(--tp-surface);
  outline: none;
}

.trigger:disabled {
  opacity: 0.6;
  cursor: default;
}

.trigger.empty .trigger-text {
  color: var(--tp-text-muted);
}

.trigger-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lead {
  flex: none;
  color: var(--tp-text-muted);
}

.note {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
  color: var(--tp-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.chevron {
  flex: none;
  color: var(--tp-text-muted);
  transition: transform 0.18s var(--tp-spring);
}

.trigger.open .chevron {
  transform: rotate(180deg);
}

p {
  margin-top: 6px;
}

.backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--tp-z-menu);
}

.panel {
  position: absolute;
  display: flex;
  flex-direction: column;
  width: max-content;
  max-width: min(720px, calc(100vw - 24px));
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
  outline: none;
  opacity: 0;
  transform: scale(0.96) translateY(-4px);
  transform-origin: 0 0;
  transition:
    transform 0.2s var(--tp-spring),
    opacity 0.12s;
}

.panel.up {
  transform: scale(0.96) translateY(4px);
  transform-origin: 0 100%;
}

.panel.shown {
  opacity: 1;
  transform: none;
}

.search-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--tp-border);
}

.search-icon {
  flex: none;
  color: var(--tp-text-muted);
}

.search-input {
  flex: 1;
  min-width: 0;
  height: 28px;
  border: 0;
  background: transparent;
  color: var(--tp-text);
  font-size: 13px;
  outline: none;
}

.search-input::placeholder {
  color: var(--tp-text-faint);
}

.list {
  flex: 1;
  overflow-y: auto;
  overscroll-behavior: contain;
  margin: 0;
  padding: 6px;
  list-style: none;
}

.no-match {
  padding: 14px 10px;
  color: var(--tp-text-muted);
  font-size: 13px;
  text-align: center;
}

.group {
  padding: 8px 10px 4px;
  color: var(--tp-text-muted);
  font-size: 12px;
}

.opt {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--tp-radius-m);
  color: var(--tp-text);
  font-size: 13.5px;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.1s;
}

.opt.active {
  background: var(--tp-soft);
}

.opt.chosen {
  background: color-mix(in srgb, var(--tp-secondary) 11%, transparent);
}

.opt.chosen.active {
  background: color-mix(in srgb, var(--tp-secondary) 16%, transparent);
}

.opt:disabled {
  opacity: 0.48;
  cursor: default;
}

.opt-body {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.opt-label {
  overflow-wrap: anywhere;
  white-space: normal;
  font-weight: 450;
}

.opt.chosen .opt-label {
  font-weight: 600;
}

.opt-hint {
  color: var(--tp-text-muted);
  font-size: 12px;
  overflow-wrap: anywhere;
  white-space: normal;
}

.opt-check {
  flex: none;
  margin-top: 2px;
  color: var(--tp-secondary);
}

:root[data-motion='less'] .panel {
  transform: none;
}
</style>
