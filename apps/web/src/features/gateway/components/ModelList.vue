<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useMakers } from '../makers'
import { groupModels, makerOf, makersOf, recentModels, searchModels, type ModelChoice } from '../models'

/**
 * Many models to choose from: by name, by maker, with the keys or the mouse. `chosen` is one name, or a set of
 * them where several can be chosen; then the rows are ticked and the list stays.
 */
const props = defineProps<{
  models: readonly ModelChoice[]
  label: string
  chosen?: string | ReadonlySet<string>
  /** A name that is not in the list can be taken as well: a service may know more than it lists. */
  free?: boolean
  /** The last ones chosen in this browser come first. */
  recent?: boolean
  /** Whoever opens it wants to type at once. */
  focused?: boolean
}>()
const emit = defineEmits<{ choose: [name: string]; /** Everything that is shown now, where several can be chosen. */ all: [names: string[]] }>()

const preferences = usePreferences()
const { nameOf, iconOf } = useMakers()

const FEW = 8
const id = useId()
const query = ref('')
const maker = ref('')
const active = ref(0)
const list = ref<HTMLElement | null>(null)
const several = computed(() => typeof props.chosen === 'object')
const isChosen = (name: string) => (typeof props.chosen === 'object' ? props.chosen.has(name) : props.chosen === name)

const makers = computed(() => makersOf(props.models))
/** Counted among what is found; the chosen one stays, so that it can be left again. */
const pills = computed(() => {
  const found = searchModels(props.models, query.value, nameOf)
  const counts = new Map(makersOf(found).map((m) => [m.id, m.count]))
  return [
    { value: '', label: t('common.all'), count: found.length },
    ...makers.value
      .filter((m) => counts.has(m.id) || m.id === maker.value)
      .map((m) => ({ value: m.id, label: nameOf(m.id), icon: iconOf(m.id), count: counts.get(m.id) ?? 0 })),
  ]
})
watch(makers, (now) => maker.value && !now.some((m) => m.id === maker.value) && (maker.value = ''))

const shown = computed(() => {
  const some = maker.value ? props.models.filter((m) => makerOf(m) === maker.value) : props.models
  if (query.value.trim()) return [{ id: 'found', title: '', models: searchModels(some, query.value, nameOf) }]
  const last = props.recent && !maker.value ? recentModels(preferences.recentModels).flatMap((name) => some.filter((m) => m.name === name)) : []
  const groups = groupModels(some).map((g) => ({ ...g, title: g.id === 'alias' ? t('gateway.pick.alias') : nameOf(g.id) }))
  return [
    ...(last.length && some.length > FEW ? [{ id: 'recent', title: t('gateway.pick.recent'), models: last }] : []),
    ...(groups.length > 1 ? groups : groups.map((g) => ({ ...g, title: '' }))),
  ].filter((g) => g.models.length)
})
/** What is typed, where no model has just that name. */
const typed = computed(() => {
  const name = query.value.trim()
  return props.free && name && !/\s/.test(name) && !props.models.some((m) => m.name === name) ? name : null
})
/** Every row, as the keys go through them. */
const rows = computed(() => [...shown.value.flatMap((g) => g.models.map((m) => m.name)), ...(typed.value ? [typed.value] : [])])
/** What is narrowed down, and not chosen yet: to be taken in one go. */
const left = computed(() => (several.value && (query.value.trim() || maker.value) ? rows.value.filter((name) => !isChosen(name)) : []))
/** Where a group begins among them. */
const starts = computed(() => shown.value.map((_, n) => shown.value.slice(0, n).reduce((sum, g) => sum + g.models.length, 0)))

watch([query, maker], () => {
  active.value = 0
  list.value?.scrollTo?.({ top: 0 })
})
function toActive(block: 'center' | 'nearest') {
  void nextTick(() => list.value?.querySelector(`#${CSS.escape(`${id}-${active.value}`)}`)?.scrollIntoView?.({ block }))
}
/** To be called when it is shown: on the one that is chosen now. */
function begin() {
  query.value = maker.value = ''
  active.value = Math.max(0, several.value ? 0 : rows.value.findIndex(isChosen))
  toActive('center')
}
defineExpose({ begin })

function onKey(event: KeyboardEvent) {
  const last = rows.value.length - 1
  const to = { ArrowDown: active.value >= last ? 0 : active.value + 1, ArrowUp: active.value <= 0 ? last : active.value - 1, PageDown: Math.min(last, active.value + 8), PageUp: Math.max(0, active.value - 8) }[event.key]
  if (to !== undefined) {
    event.preventDefault()
    active.value = to
    toActive('nearest')
  } else if (event.key === 'Enter' && !event.isComposing) {
    event.preventDefault()
    const name = rows.value[active.value]
    if (name) emit('choose', name)
  }
}
</script>

<template>
  <div class="models">
    <div v-if="models.length >= FEW || free" class="top" @keydown="onKey">
      <div class="search">
        <Icon name="search" :size="15" />
        <input
          v-model="query"
          type="search"
          role="combobox"
          aria-expanded="true"
          aria-autocomplete="list"
          :aria-controls="`${id}-list`"
          :aria-activedescendant="rows.length ? `${id}-${active}` : undefined"
          :aria-label="t('gateway.pick.search')"
          :placeholder="t('gateway.pick.search')"
          autocomplete="off"
          autocapitalize="off"
          spellcheck="false"
          :data-autofocus="focused || undefined"
        />
      </div>
      <PillFilter v-if="makers.length > 1 && models.length >= FEW" v-model="maker" :options="pills" :label="t('gateway.pick.maker')" names class="makers" />
      <UiButton v-if="left.length > 1" kind="link" size="s" class="all" @click="emit('all', left)">{{ t('gateway.pick.all', { count: left.length }) }}</UiButton>
    </div>
    <div :id="`${id}-list`" ref="list" class="list" role="listbox" :aria-label="label" :aria-multiselectable="several || undefined">
      <section v-for="(group, g) in shown" :key="group.id" role="group" :aria-label="group.title || label">
        <p v-if="group.title" class="title">{{ group.title }}</p>
        <button
          v-for="(model, n) in group.models"
          :id="`${id}-${starts[g]! + n}`"
          :key="model.name"
          type="button"
          role="option"
          tabindex="-1"
          :class="{ active: starts[g]! + n === active }"
          :aria-selected="isChosen(model.name)"
          @pointermove="active = starts[g]! + n"
          @click="emit('choose', model.name)"
        >
          <i v-if="several" class="tick" :class="{ on: isChosen(model.name) }" aria-hidden="true"><Icon v-if="isChosen(model.name)" name="check" :size="12" /></i>
          <Icon v-if="iconOf(model.maker)" :name="iconOf(model.maker)!" :size="16" />
          <span v-else class="none" aria-hidden="true" />
          <span class="name">{{ model.name }}</span>
          <span v-if="model.alias_of" class="tp-sub behind">{{ model.alias_of }}</span>
          <Icon v-if="!several && isChosen(model.name)" name="check" :size="15" class="now" />
        </button>
      </section>
      <p v-if="!rows.length" class="tp-sub nothing">{{ t('gateway.noModelsMatch') }}</p>
      <button
        v-if="typed"
        :id="`${id}-${rows.length - 1}`"
        type="button"
        role="option"
        tabindex="-1"
        :class="{ active: active === rows.length - 1 }"
        :aria-selected="isChosen(typed)"
        @pointermove="active = rows.length - 1"
        @click="emit('choose', typed)"
      >
        <Icon name="plus" :size="16" />
        <span class="name">{{ t('gateway.pick.typed', { name: typed }) }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.models {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 8px;
  min-height: 0;
}

.top {
  display: grid;
  gap: 8px;
}

.search {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 38px;
  padding: 0 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  color: var(--tp-text-faint);
}

.search:focus-within {
  border-color: var(--tp-focus);
}

.search input {
  flex: 1;
  min-width: 0;
  padding: 0;
  border: 0;
  background: none;
  color: var(--tp-text);
  outline: none;
}

.makers {
  --tp-pill-height: 30px;
}

.all {
  justify-self: start;
}

/* In one line that can be moved: the models themselves need the room. */
@media (max-width: 560px) {
  .makers {
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
  }
}

.list {
  overflow: auto;
  max-height: var(--tp-models-height, min(360px, 46dvh));
  overscroll-behavior: contain;
}

.title {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 8px 10px 4px;
  background: var(--tp-models-ground, var(--tp-surface));
  color: var(--tp-text-muted);
  font-size: 12px;
  font-weight: 550;
}

button[role='option'] {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  min-height: 36px;
  padding: 6px 10px;
  border-radius: var(--tp-radius);
  text-align: left;
}

button.active {
  background: var(--tp-soft-strong);
}

.name {
  min-width: 0;
  font-family: var(--tp-mono);
  font-size: 13px;
  overflow-wrap: anywhere;
}

.behind {
  overflow: hidden;
  min-width: 0;
  margin-left: auto;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.none {
  flex: none;
  width: 16px;
}

.now {
  flex: none;
  margin-left: auto;
  color: var(--tp-primary);
}

.tick {
  display: grid;
  flex: none;
  place-items: center;
  width: 17px;
  height: 17px;
  border: 1.5px solid var(--tp-text-faint);
  border-radius: 5px;
}

.tick.on {
  border-color: var(--tp-primary);
  background: var(--tp-primary);
  color: var(--tp-on-primary);
}

.nothing {
  padding: 14px 10px;
}

@media (pointer: coarse) {
  button[role='option'] {
    min-height: 44px;
  }
}
</style>
