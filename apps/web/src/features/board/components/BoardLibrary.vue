<script setup lang="ts">
import { computed } from 'vue'

import { useLook } from '@/app/look'
import { t } from '@/shared/i18n/text'
import { rem } from '@/shared/lib/rem'

import { newItem } from '../choices'
import { BOARD_KINDS, type BoardContent, type BoardItem, type BoardKind } from '../content'
import BoardCard from '../surface/BoardCard.vue'
import BoardGround from '../surface/BoardGround.vue'
import { sizeOf } from '../surface/layout'

/** What can be put on the board, small and as it would look. Press one to add it, or drag it to its place. */
defineProps<{ content: BoardContent }>()
const emit = defineEmits<{ take: [event: PointerEvent, item: BoardItem, from: HTMLElement]; add: [kind: BoardKind] }>()
const look = useLook()

const SCALE = 0.62
const cards = computed(() =>
  (Object.keys(BOARD_KINDS) as BoardKind[]).map((kind) => {
    const item = newItem(`library-${kind}`, kind)
    const { w, h } = sizeOf(item.size)
    const name = t(`board.kinds.${kind}.name`)
    return { kind, item, name, label: t('board.add', { name, about: t(`board.kinds.${kind}.about`) }), w, h }
  }),
)

const take = (event: PointerEvent, item: BoardItem) => emit('take', event, item, (event.currentTarget as HTMLElement).querySelector<HTMLElement>('.card-place')!)
/** A press of the pointer is told by whoever follows it; this one is the keyboard's. */
const byKey = (event: MouseEvent, kind: BoardKind) => event.detail === 0 && emit('add', kind)
</script>

<template>
  <BoardGround :content="content" :dark="look.dark" :clear="0" class="library" role="group" :aria-label="t('board.library')">
    <button v-for="card in cards" :key="card.kind" type="button" :title="t(`board.kinds.${card.kind}.about`)" @pointerdown="take($event, card.item)" @click="byKey($event, card.kind)">
      <span class="preview" :style="{ width: rem(card.w * SCALE), height: rem(card.h * SCALE) }" aria-hidden="true" inert>
        <span class="card-place" :style="{ width: rem(card.w), height: rem(card.h), transform: `scale(${SCALE})` }"><BoardCard :item="card.item" /></span>
      </span>
      <b aria-hidden="true">{{ card.name }}</b>
      <span class="tp-visually-hidden">{{ card.label }}</span>
    </button>
  </BoardGround>
</template>

<style scoped>
/* More than fit scroll sideways; the last one fades out instead of ending in a line. */
.library {
  display: flex;
  gap: 14px;
  overflow-x: auto;
  padding: 2px 40px 8px 2px;
  mask: linear-gradient(90deg, #000 calc(100% - 40px), transparent);
  scrollbar-width: thin;
}

button {
  position: relative;
  flex: none;
  border-radius: 14px;
  text-align: center;
  cursor: grab;
  touch-action: pan-x;
}

.preview,
.card-place {
  display: block;
  position: relative;
  text-align: left;
}

.card-place {
  transform-origin: 0 0;
}

/* Here they are pictures on a white page, not glass over something. */
.library :deep(.glass) {
  background: var(--tp-surface);
  box-shadow: 0 0 0 1px var(--tp-border);
  backdrop-filter: none;
  transition: background-color 0.16s;
}

.library :deep(.glass)::before {
  display: none;
}

button:hover :deep(.glass) {
  background: var(--tp-soft);
}

button:active .preview {
  transform: scale(0.98);
}

b {
  display: block;
  margin-top: 6px;
  color: var(--tp-text);
  font-size: 12px;
  font-weight: 500;
}
</style>
