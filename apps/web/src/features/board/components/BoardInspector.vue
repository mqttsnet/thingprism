<script setup lang="ts">
import { computed, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import type { BoardAbilities } from '@/shared/native/board'
import Icon from '@/shared/ui/Icon.vue'
import RangeField from '@/shared/ui/RangeField.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { RANGES, type Choices } from '../choices'
import { AUTO, BOARD_DRAWS, BOARD_KINDS, type BoardContent, type BoardDraw, type BoardItem, type BoardSize } from '../content'
import { useBoard } from '../store'
import { KINDS } from '../surface/kinds'
import { columnsOf, SPANS } from '../surface/layout'

/** At the side: how the whole board looks, or one card once it was chosen. */
const props = defineProps<{ item: BoardItem | undefined; content: BoardContent; /** Null in a browser: there the board is a part of our page. */ abilities: BoardAbilities | null }>()
const emit = defineEmits<{ back: []; remove: [id: string] }>()
const board = useBoard()

type Look = Choices['look']
const choice = <K extends keyof Look>(key: K) => computed({ get: () => board.look[key], set: (value: Look[K] | null) => value !== null && board.set(key, value) })
const [shape, colour, size, clear, top, fullScreen, through] = [choice('shape'), choice('colour'), choice('size'), choice('clear'), choice('top'), choice('hide_in_full_screen'), choice('click_through')]

const wide = computed(() => board.items.some((item) => SPANS[item.size][0] > 1))
const columns = computed({ get: () => columnsOf(board.look) as Look['columns'], set: (value: Look['columns'] | null) => value && board.set('columns', value) })
const COLUMNS = [1, 2, 3, 4] as const

const sizes = computed(() => (props.item ? (BOARD_KINDS[props.item.kind] as readonly BoardSize[]).map((value) => ({ value, label: t(`board.sizes.${value}`) })) : []))
const own = <K extends 'size' | 'draw' | 'of'>(key: K) =>
  computed({ get: () => props.item?.[key] ?? null, set: (value: BoardItem[K] | null) => value !== null && props.item && board.change(props.item.id, { [key]: value }) })
const [itemSize, itemDraw, itemOf] = [own('size'), own('draw'), own('of')]

const about = computed(() => (props.item ? KINDS[props.item.kind] : undefined))
const things = computed(() => {
  const { accounts, pools, proxies } = props.content
  switch (about.value?.of) {
    case 'accounts':
      return accounts.map((a) => ({ id: a.id, name: a.name, icon: a.vendor }))
    case 'pools':
      return pools.map((p) => ({ id: p.id, name: p.name, icon: 'pool' }))
    case 'proxies':
      return proxies.map((p) => ({ id: p.id, name: p.name, icon: 'globe' }))
    default:
      return []
  }
})
/** One that is gone counts as the one in use, which is what the card shows then. */
const chosen = computed(() => (things.value.some((thing) => thing.id === itemOf.value) ? itemOf.value : AUTO))

const heading = ref<HTMLElement | null>(null)
defineExpose({ focus: () => heading.value?.focus() })

function pick(event: KeyboardEvent) {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
  if (!step) return
  event.preventDefault()
  const all = [...(event.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('button')]
  const next = all[(all.indexOf(event.target as HTMLElement) + step + all.length) % all.length]
  next?.focus()
  next?.click()
}
</script>

<template>
  <aside class="inspector" @keydown.esc.stop="item && emit('back')">
    <template v-if="item && about">
      <button type="button" class="back" @click="emit('back')"><Icon name="back" :size="15" />{{ t('board.style') }}</button>
      <h2 ref="heading" tabindex="-1">{{ t(`board.kinds.${item.kind}.name`) }}</h2>
      <p class="tp-sub">{{ t(`board.kinds.${item.kind}.about`) }}</p>
      <template v-if="sizes.length > 1">
        <p class="label">{{ t('board.size') }}</p>
        <Segmented v-model="itemSize" :label="t('board.size')" :options="sizes" fill />
      </template>
      <template v-if="about.draws && item.size === 's'">
        <p class="label">{{ t('board.draw.title') }}</p>
        <Segmented v-model="itemDraw" :label="t('board.draw.title')" :options="BOARD_DRAWS.map((value: BoardDraw) => ({ value, label: t(`board.draw.${value}`) }))" fill />
      </template>
      <template v-if="about.of && things.length">
        <p class="label">{{ t(`board.which.${about.of}`) }}</p>
        <div class="things" role="radiogroup" :aria-label="t(`board.which.${about.of}`)" @keydown="pick">
          <button type="button" role="radio" :aria-checked="chosen === AUTO" :tabindex="chosen === AUTO ? 0 : -1" @click="itemOf = AUTO">
            <Icon name="auto" :size="16" /><span>{{ t('board.inUse') }}<small>{{ t(`board.inUseHint.${about.of}`) }}</small></span>
          </button>
          <button v-for="thing in things" :key="thing.id" type="button" role="radio" :aria-checked="chosen === thing.id" :tabindex="chosen === thing.id ? 0 : -1" @click="itemOf = thing.id">
            <Icon :name="thing.icon" :size="16" /><span class="tp-ellipsis">{{ thing.name }}</span>
          </button>
        </div>
      </template>
      <button type="button" class="remove" @click="emit('remove', item.id)">{{ t('board.remove') }}</button>
    </template>

    <template v-else>
      <h2>{{ t('board.style') }}</h2>
      <p class="label">{{ t('board.shape.title') }}</p>
      <Segmented v-model="shape" :label="t('board.shape.title')" :options="(['board', 'pill'] as const).map((value) => ({ value, label: t(`board.shape.${value}`) }))" fill />
      <p class="label">{{ t('board.columns') }}</p>
      <Segmented v-model="columns" :label="t('board.columns')" :options="COLUMNS.map((value) => ({ value, label: String(value), disabled: value === 1 && wide }))" fill />
      <p class="label">{{ t('board.colour.title') }}</p>
      <Segmented v-model="colour" :label="t('board.colour.title')" :options="(['auto', 'light', 'dark'] as const).map((value) => ({ value, label: t(`board.colour.${value}`) }))" fill />
      <p class="label range"><span>{{ t('board.size') }}</span><output>{{ t('board.percent', { value: size }) }}</output></p>
      <RangeField v-model="size" :label="t('board.size')" v-bind="RANGES.size" class="slider" />
      <p class="label range"><span>{{ t('board.clear') }}</span><output>{{ t('board.percent', { value: clear }) }}</output></p>
      <RangeField v-model="clear" :label="t('board.clear')" v-bind="RANGES.clear" class="slider" />
      <div v-if="abilities?.board" class="switches">
        <SettingRow :title="t('board.top')" dense><UiSwitch v-model="top" :label="t('board.top')" /></SettingRow>
        <SettingRow :title="t('board.fullScreen')" dense><UiSwitch v-model="fullScreen" :label="t('board.fullScreen')" /></SettingRow>
        <SettingRow v-if="abilities.click_through" :title="t('board.through')" :description="t('board.throughHint')" dense>
          <UiSwitch v-model="through" :label="t('board.through')" />
        </SettingRow>
      </div>
    </template>
  </aside>
</template>

<style scoped>
.inspector {
  min-width: 0;
}

h2 {
  font-size: 14px;
  font-weight: 600;
  outline: none;
}

.label {
  margin: 12px 0 5px;
  color: var(--tp-text-muted);
  font-size: 12px;
}

.range {
  display: flex;
  justify-content: space-between;
  margin-bottom: 0;
  font-variant-numeric: tabular-nums;
}

.slider {
  width: 100%;
}

.switches {
  margin-top: 10px;
  border-top: 1px solid var(--tp-border);
}

.back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin: -3px 0 8px;
  color: var(--tp-text-muted);
}

.back:hover {
  color: var(--tp-text);
}

.things {
  display: grid;
  gap: 1px;
  overflow-y: auto;
  max-height: 260px;
  margin: 0 -9px;
}

.things button {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  min-height: 34px;
  padding: 4px 9px;
  border-radius: var(--tp-radius-m);
}

.things button:hover {
  background: var(--tp-soft);
}

.things button[aria-checked='true'] {
  background: var(--tp-soft-strong);
  font-weight: 600;
}

.things button:focus-visible {
  outline-offset: -2px;
}

small {
  display: block;
  color: var(--tp-text-muted);
  font-size: 12px;
  font-weight: 400;
}

.remove {
  margin-top: 16px;
  color: var(--tp-error);
}

.remove:hover {
  text-decoration: underline;
}
</style>
