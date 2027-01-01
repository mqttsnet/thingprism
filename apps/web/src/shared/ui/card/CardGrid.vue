<script setup lang="ts" generic="T">
import { computed } from 'vue'

import EntityCard from './EntityCard.vue'
import { useCardExtensions } from './extend'
import type { CardKinds, CardModel } from './types'

/**
 * Many of a kind as cards. `card` says what each shows; the rest is the same for everybody: how many fit in a
 * row, which one is open, selecting some of them, and the slots of the card (`#actions="{ item }"`).
 */
const props = defineProps<{
  items: readonly T[]
  /** Which kind of card (`CardKinds`), for those who add something to it. It does not change. */
  kind?: keyof CardKinds
  card: (item: T) => CardModel
  /** The one whose details are open. */
  current?: string | null
  /** A press on a card leads somewhere: on all of them, or on those it says. */
  opens?: boolean | ((item: T) => boolean)
  /** What the box to select one is called; with it they can be selected. */
  selectLabel?: (item: T) => string
  testid?: string
  /** Attributes by which a page finds a card again. */
  attrs?: (item: T) => Record<string, string>
}>()
const selected = defineModel<ReadonlySet<string>>('selected')
const emit = defineEmits<{ open: [item: T] }>()
defineSlots<Record<string, ((props: { item: T; model: CardModel }) => unknown) | undefined>>()

const extended = useCardExtensions<T>(props.kind)
const cards = computed(() => props.items.map((item) => ({ item, model: extended(props.card(item), item) })))
const leads = (item: T) => (typeof props.opens === 'function' ? props.opens(item) : props.opens === true)

function select(id: string, on: boolean) {
  const next = new Set(selected.value)
  if (on) next.add(id)
  else next.delete(id)
  selected.value = next
}
</script>

<template>
  <ul class="tp-cards" :class="{ picking: !!selected?.size }">
    <EntityCard
      v-for="{ item, model } in cards"
      :key="model.id"
      :model="model"
      :data-testid="testid"
      v-bind="attrs?.(item)"
      :current="model.id === current"
      :opens="leads(item)"
      :selected="selectLabel && selected ? selected.has(model.id) : undefined"
      :select-label="selectLabel?.(item)"
      @open="emit('open', item)"
      @select="(on) => select(model.id, on)"
    >
      <template v-for="(_, name) in $slots" :key="name" #[name]><slot :name="name" :item="item" :model="model" /></template>
    </EntityCard>
  </ul>
</template>
