<script setup lang="ts">
import { computed, ref, toRef, watch } from 'vue'

import { useOverlay } from './overlays'
import { useFocusTrap } from './useFocusTrap'
import { usePresence } from './usePresence'

/** A small panel under the button that opened it (notifications). A press elsewhere closes it. */
const props = withDefaults(defineProps<{ anchor: HTMLElement | null; label: string; width?: number }>(), { width: 340 })
const open = defineModel<boolean>('open', { required: true })

const { mounted, shown } = usePresence(toRef(() => open.value))
const panel = ref<HTMLElement | null>(null)
const place = ref({ right: 12, top: 46, origin: 0 })

watch(
  open,
  (is) => {
    const at = is ? props.anchor?.getBoundingClientRect() : undefined
    if (!at) return
    const right = Math.max(8, innerWidth - at.right - 12)
    place.value = { right, top: at.bottom + 6, origin: innerWidth - right - (at.left + at.width / 2) }
  },
  { immediate: true },
)

function close() {
  open.value = false
}

useOverlay(open, close)
useFocusTrap(panel, computed(() => open.value && mounted.value))
</script>

<template>
  <Teleport to="body">
    <div v-if="mounted" class="backdrop" :inert="!open" @pointerdown.self.prevent="close">
      <section
        ref="panel"
        class="popover tp-pop"
        :class="{ shown }"
        role="dialog"
        tabindex="-1"
        :aria-label="label"
        :style="{
          right: `${place.right}px`,
          top: `${place.top}px`,
          width: `min(${width}px, calc(100vw - 16px))`,
          transformOrigin: `calc(100% - ${place.origin}px) 0`,
        }"
      >
        <slot />
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--tp-z-popover);
}

.popover {
  position: absolute;
  overflow: auto;
  max-height: min(560px, calc(100dvh - 80px));
  padding: 8px;
  border-radius: 18px;
  background: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
  outline: none;
  opacity: 0;
  transform: scale(0.92);
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    opacity 0.16s;
}

.shown {
  opacity: 1;
  transform: none;
}

@media (prefers-reduced-motion: reduce) {
  .popover {
    transform: none;
  }
}
</style>
