<script setup lang="ts">
import { computed, ref, toRef, useId } from 'vue'

import { t } from '../i18n/text'
import { rem } from '../lib/rem'
import IconButton from './IconButton.vue'
import { useOverlay } from './overlays'
import { useFocusTrap } from './useFocusTrap'
import { usePresence } from './usePresence'
import { provideRow } from './row'

/**
 * One task on top of the page: it rises, the page behind dims. Closes with Escape, the cross, or a
 * press on the dimmed page. On a phone it comes from the bottom edge. The primary button goes into
 * the `footer` slot, which stays in view while the content scrolls.
 */
const props = withDefaults(
  defineProps<{
    title?: string
    description?: string
    /** Name for screen readers when there is no visible title. */
    label?: string
    width?: number
    /** Near the top instead of the middle: search. */
    top?: boolean
    /** A step that must not be closed by accident (a running one). */
    locked?: boolean
  }>(),
  { title: undefined, description: undefined, label: undefined, width: 680 },
)
defineOptions({ inheritAttrs: false })
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ closed: [] }>()

const { mounted, shown } = usePresence(toRef(() => open.value))
const panel = ref<HTMLElement | null>(null)
const titleId = useId()
const active = computed(() => open.value && mounted.value)

function close() {
  if (props.locked) return
  open.value = false
  emit('closed')
}

const below = useOverlay(open, close)
useFocusTrap(panel, active)
// Whatever row it was opened from: what is in here is not about that row.
provideRow(null)
</script>

<template>
  <Teleport to="body">
    <div v-if="mounted" class="veil" :class="{ shown, top }" :style="{ '--below': below }" :inert="!open" @pointerdown.self="close">
      <section
        ref="panel"
        v-bind="$attrs"
        class="sheet tp-pop"
        role="dialog"
        aria-modal="true"
        tabindex="-1"
        :aria-labelledby="title ? titleId : undefined"
        :aria-label="title ? undefined : label"
        :style="{ '--width': rem(width) }"
      >
        <IconButton v-if="!top && !locked" class="close" icon="x" :label="t('common.close')" @click="close" />
        <div v-if="title || $slots.header" class="head">
          <slot name="header" :title-id="titleId">
            <h2 :id="titleId">{{ title }}</h2>
          </slot>
          <p v-if="description" class="description">{{ description }}</p>
        </div>
        <div class="content"><slot /></div>
        <div v-if="$slots.footer" class="foot"><slot name="footer" /></div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.veil {
  position: fixed;
  inset: 0;
  z-index: calc(var(--tp-z-sheet) + var(--below));
  display: grid;
  /* As wide as the window, never as wide as what is inside: a terminal starts wider than a phone. */
  grid-template-columns: minmax(0, 1fr);
  place-items: center;
  padding: 20px;
  background: var(--tp-veil);
  opacity: 0;
  transition: opacity 0.22s ease-out;
}

.veil.shown {
  opacity: 1;
}

.sheet {
  position: relative;
  display: flex;
  flex-direction: column;
  width: min(var(--width), calc(100vw - 32px));
  max-height: calc(100dvh - 40px);
  border-radius: var(--tp-radius-sheet);
  background: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
  outline: none;
  transform: translateY(18px) scale(0.965);
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

.shown .sheet {
  transform: none;
}

.close {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 1;
}

.head {
  padding: 22px 52px 0 24px;
  overflow-wrap: anywhere;
}

h2 {
  font-size: 18px;
  font-weight: 650;
  letter-spacing: -0.01em;
}

.description {
  white-space: pre-line;
  margin-top: 4px;
  color: var(--tp-text-muted);
}

.content {
  min-width: 0;
  overflow: auto;
  overscroll-behavior: contain;
  padding: 0 24px 24px;
}

/* Whatever comes first keeps the same distance to the words above it. */
.head + .content > :deep(:first-child) {
  margin-top: 14px;
}

.sheet:not(:has(.head)) .content {
  padding-top: 24px;
}

.foot {
  padding: 0 24px 24px;
}

.sheet:has(.foot) .content {
  padding-bottom: 18px;
}

.top {
  place-items: start center;
}

.top .sheet {
  margin-top: 60px;
}

.top .content {
  padding: 8px !important;
}

@media (max-width: 760px) {
  .veil:not(.top) {
    place-items: end stretch;
    padding: calc(env(safe-area-inset-top) + 12px) 0 0;
  }

  .veil:not(.top) .sheet {
    width: 100%;
    /* Against the window: a percentage of a row that grows with its content is no limit. */
    max-height: calc(100dvh - env(safe-area-inset-top) - 12px);
    padding-bottom: env(safe-area-inset-bottom);
    border-radius: var(--tp-radius-l) var(--tp-radius-l) 0 0;
    transform: translateY(100%);
  }

  .veil.shown:not(.top) .sheet {
    transform: none;
  }

  .top {
    padding: calc(env(safe-area-inset-top) + 8px) 8px 8px;
  }

  .top .sheet {
    margin-top: 0;
  }
}

:root[data-motion='less'] .veil .sheet {
  transform: none !important;
}
</style>
