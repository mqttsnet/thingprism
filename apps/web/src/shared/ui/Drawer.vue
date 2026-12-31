<script setup lang="ts">
import { computed, ref, toRef, useId } from 'vue'

import { t } from '../i18n/text'
import IconButton from './IconButton.vue'
import { useOverlay } from './overlays'
import { usePresence } from './usePresence'
import { useSwipeAway } from './useSwipeAway'
import { useVisit } from './useVisit'
import { provideRow } from './row'

/**
 * Details of a row, beside the list and without dimming it: another row can be clicked while it is
 * open. It lives in the page's panel (the nearest positioned ancestor) and leaves to the right, where
 * it came from.
 */
const props = defineProps<{ title: string }>()
const open = defineModel<boolean>('open', { required: true })

const { mounted, shown } = usePresence(toRef(() => open.value))
const panel = ref<HTMLElement | null>(null)
const titleId = useId()

function close() {
  open.value = false
}

useOverlay(open, close)
useVisit(panel, computed(() => open.value && mounted.value), () => props.title)
const swipe = useSwipeAway(panel, close)
// Whatever row it was opened from: what is in here is not about that row.
provideRow(null)
</script>

<template>
  <aside v-if="mounted" ref="panel" class="drawer tp-drawer" :class="{ shown }" tabindex="-1" :inert="!open" :aria-labelledby="titleId">
    <div class="head" @pointerdown="swipe.onPointerdown">
      <slot name="icon" />
      <div class="words">
        <h2 :id="titleId" class="title" :title="title">{{ title }}</h2>
        <div class="subtitle"><slot name="subtitle" /></div>
      </div>
      <slot name="actions" />
      <IconButton icon="x" :label="t('common.close')" @click="close" />
    </div>
    <div class="content"><slot /></div>
  </aside>
</template>

<style scoped>
.drawer {
  position: absolute;
  inset: 0 0 0 auto;
  z-index: var(--tp-z-drawer);
  display: flex;
  flex-direction: column;
  width: min(620px, 100%);
  border-left: 1px solid var(--tp-border);
  border-radius: 0 var(--tp-radius-card) var(--tp-radius-card) 0;
  background: var(--tp-surface);
  box-shadow: var(--tp-drawer-shadow);
  transform: translateX(104%);
  transition: transform var(--tp-spring-time) var(--tp-spring);
  touch-action: pan-y;
  outline: none;
}

.shown {
  transform: none;
}

.head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 18px 14px 14px 22px;
  border-bottom: 1px solid var(--tp-border);
  cursor: grab;
  user-select: none;
}

.head:active {
  cursor: grabbing;
}

.words {
  flex: 1;
  min-width: 0;
}

h2 {
  font-size: 17px;
  font-weight: 650;
  line-height: 1.3;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.subtitle {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--tp-text-muted);
  font-size: 13px;
}

.content {
  flex: 1;
  overflow: auto;
  overscroll-behavior: contain;
  padding: 20px 22px 24px;
}

@media (max-width: 860px) {
  .drawer {
    width: 100%;
    border-radius: var(--tp-radius-card);
  }
}

@media (max-width: 760px) {
  .drawer {
    position: fixed;
    z-index: var(--tp-z-sheet);
    padding: env(safe-area-inset-top) 0 env(safe-area-inset-bottom);
    border-left: 0;
    border-radius: 0;
  }
}

:root[data-motion='less'] .drawer {
  transform: none;
  opacity: 0;
}

:root[data-motion='less'] .shown {
  opacity: 1;
}
</style>
