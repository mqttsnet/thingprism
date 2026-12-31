<script setup lang="ts">
import { computed } from 'vue'

import type { BoardDeed } from '@/shared/native/board'
import { rem } from '@/shared/lib/rem'

import type { BoardItem } from '../content'
import BoardCard from './BoardCard.vue'
import { pack } from './layout'

/** The cards in their places. What a surface adds to one (handles in the settings) comes in the slot. */
const props = withDefaults(
  defineProps<{ items: readonly BoardItem[]; columns: number; scale?: number; live?: boolean; /** This one is in the hand: its place is kept free. */ lifted?: string | null }>(),
  { scale: 1, lifted: null },
)
const emit = defineEmits<{ do: [what: BoardDeed] }>()
defineSlots<{ default?: (scope: { item: BoardItem; index: number }) => unknown }>()

const packed = computed(() => pack(props.items, props.columns))
/** In one fixed order in the page, so that a card that moves is the same element and glides. */
const cards = computed(() => props.items.map((item, index) => ({ item, index, at: packed.value.at[index]! })).sort((a, b) => a.item.id.localeCompare(b.item.id)))
const place = ({ x, y, w, h }: { x: number; y: number; w: number; h: number }) => ({ transform: `translate(${rem(x)}, ${rem(y)})`, width: rem(w), height: rem(h) })
</script>

<template>
  <div class="grid" :style="{ width: rem(packed.w * scale), height: rem(packed.h * scale) }">
    <div class="cards" :style="{ width: rem(packed.w), height: rem(packed.h), transform: `scale(${scale})` }">
      <div v-for="{ item, index, at } in cards" :key="item.id" class="place" :class="{ lifted: lifted === item.id }" :data-item="item.id" :style="[place(at), { '--order': index }]">
        <BoardCard :item="item" :live="live" @do="(what) => emit('do', what)" />
        <slot :item="item" :index="index" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.grid {
  position: relative;
  transition:
    width var(--tp-board-spring-time) var(--tp-board-spring),
    height var(--tp-board-spring-time) var(--tp-board-spring);
}

.cards {
  position: absolute;
  top: 0;
  left: 0;
  transform-origin: 0 0;
}

.place {
  position: absolute;
  top: 0;
  left: 0;
  transition:
    transform var(--tp-board-spring-time) var(--tp-board-spring),
    width var(--tp-board-spring-time) var(--tp-board-spring),
    height var(--tp-board-spring-time) var(--tp-board-spring),
    opacity 0.2s;
}

.lifted {
  opacity: 0.28;
}
</style>
