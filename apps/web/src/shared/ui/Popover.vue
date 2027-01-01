<script setup lang="ts">
import { computed, ref, toRef, watch } from 'vue'

import { rem } from '../lib/rem'
import { useOverlay } from './overlays'
import { placeAt, type Placement } from './placement'
import { useFocusTrap } from './useFocusTrap'
import { usePresence } from './usePresence'
import { provideRow } from './row'

/** A small panel at the button that opened it (notifications, quota). A press elsewhere closes it. */
const props = withDefaults(
  defineProps<{
    anchor: HTMLElement | null
    label: string
    width?: number
    height?: number
    /** What lies in it brings its own surfaces, so the page shows through between them. */
    glass?: boolean
  }>(),
  { width: 380, height: 560 },
)
const open = defineModel<boolean>('open', { required: true })

const { mounted, shown } = usePresence(toRef(() => open.value))
const panel = ref<HTMLElement | null>(null)
/** Opened from a dialog or a drawer: it lies above that one. */
const nested = ref(false)
const place = ref<Placement>({ side: 'right', inset: 12, up: false, offset: 46, origin: 0 })

watch(
  open,
  (is) => {
    const at = is ? props.anchor?.getBoundingClientRect() : undefined
    if (!at) return
    place.value = placeAt(at, { width: innerWidth, height: innerHeight })
    nested.value = !!props.anchor?.closest('[role="dialog"]')
  },
  { immediate: true },
)

const position = computed(() => {
  const { side, inset, up, offset, origin } = place.value
  const width = `min(${rem(props.width)}, calc(100vw - 16px))`
  return {
    width,
    // Never past the edge it grows towards.
    maxHeight: `min(${rem(props.height)}, calc(100dvh - 80px), calc(100dvh - ${offset + 8}px))`,
    // Never past the other edge, however wide the panel is.
    [side]: `min(${inset}px, calc(100vw - ${width} - 8px))`,
    [up ? 'bottom' : 'top']: `${offset}px`,
    transformOrigin: `${side === 'left' ? `${origin}px` : `calc(100% - ${origin}px)`} ${up ? '100%' : '0'}`,
  }
})

function close() {
  open.value = false
}

useOverlay(open, close)
useFocusTrap(panel, computed(() => open.value && mounted.value))
// Whatever row it was opened from: what is in here is not about that row.
provideRow(null)
</script>

<template>
  <Teleport to="body">
    <div v-if="mounted" class="backdrop" :class="{ nested }" :inert="!open" @pointerdown.self.prevent="close">
      <section
        ref="panel"
        class="popover tp-pop"
        :class="{ shown, glass }"
        role="dialog"
        tabindex="-1"
        :aria-label="label"
        :style="position"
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

.nested {
  z-index: var(--tp-z-menu);
}

.popover {
  position: absolute;
  overflow: auto;
  padding: 8px;
  border-radius: var(--tp-radius-l);
  background: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
  outline: none;
  opacity: 0;
  transform: scale(0.92);
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    opacity 0.16s;
}

.glass {
  border-radius: var(--tp-radius-sheet);
  background: color-mix(in srgb, var(--tp-page) 68%, transparent);
  backdrop-filter: blur(30px) saturate(1.8);
}

:root[data-glass='off'] .glass {
  background: var(--tp-page);
  backdrop-filter: none;
}

.shown {
  opacity: 1;
  transform: none;
}

:root[data-motion='less'] .popover {
  transform: none;
}
</style>
