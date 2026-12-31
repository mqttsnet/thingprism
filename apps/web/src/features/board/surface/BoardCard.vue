<script setup lang="ts">
import { computed } from 'vue'

import type { BoardDeed } from '@/shared/native/board'
import { t } from '@/shared/i18n/text'

import type { BoardItem } from '../content'
import { FACES } from './faces'
import { deedOf } from './kinds'
import { useBoardView } from './view'

/** One card. `live`: a click leads to what it is about. */
const props = defineProps<{ item: BoardItem; live?: boolean }>()
const emit = defineEmits<{ do: [what: BoardDeed] }>()
const { view } = useBoardView()

const name = computed(() => t(`board.kinds.${props.item.kind}.name`))
const deed = computed(() => (props.live ? deedOf(props.item, view.value.content, view.value.now) : null))
/** The one card whose rows can be chosen by themselves. */
const rows = computed(() => (props.item.kind === 'work' ? { live: props.live, onDo: (what: BoardDeed) => emit('do', what) } : {}))

function press(event: KeyboardEvent) {
  if (!deed.value || event.target !== event.currentTarget) return
  event.preventDefault()
  emit('do', deed.value)
}
</script>

<template>
  <div
    class="card glass"
    :class="[`size-${item.size}`, { opens: deed }]"
    :role="deed ? 'button' : 'group'"
    :tabindex="deed ? 0 : undefined"
    :aria-label="deed ? undefined : name"
    @click="deed && emit('do', deed)"
    @keydown.enter="press"
    @keydown.space="press"
  >
    <span v-if="deed" class="tp-visually-hidden">{{ name }}</span>
    <component :is="FACES[item.kind]" :key="`${item.kind} ${item.size} ${item.draw}`" :item="item" v-bind="rows" />
  </div>
</template>

<style scoped>
.card {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 14px;
  border-radius: 22px;
}

.card > :deep(*) {
  animation: arrive 0.28s ease-out;
}

/* A mouse on the desktop is on its way somewhere: only a press is answered. */
.opens:active {
  filter: brightness(0.96);
}

@keyframes arrive {
  from {
    opacity: 0;
    filter: blur(6px);
  }
}
</style>
