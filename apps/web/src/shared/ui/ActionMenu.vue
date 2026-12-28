<script setup lang="ts">
import { computed, nextTick, ref, toRef } from 'vue'

import { t } from '../i18n/text'
import Icon from './Icon.vue'
import IconButton from './IconButton.vue'
import { useOverlay } from './overlays'
import { usePresence } from './usePresence'

/**
 * The 更多 button of a row and its menu. The menu grows out of the button, opens upwards near the
 * lower edge, and is worked with the arrow keys.
 */
export interface MenuAction {
  key: string
  label: string
  icon: string
  run: () => void
}

const props = withDefaults(defineProps<{ actions: readonly MenuAction[]; label?: string; icon?: string }>(), {
  label: undefined,
  icon: 'more',
})
const name = computed(() => props.label ?? t('common.more'))

const EDGE = 10
const GAP = 4

const open = ref(false)
const { mounted, shown } = usePresence(toRef(() => open.value))
const trigger = ref<InstanceType<typeof IconButton> | null>(null)
const menu = ref<HTMLElement | null>(null)
const position = ref({ left: 0, top: 0, up: false })
const button = computed(() => trigger.value?.$el as HTMLElement | undefined)

function toggle() {
  if (open.value) return close()
  open.value = true
  void nextTick(() => {
    place()
    items()[0]?.focus({ preventScroll: true })
  })
}

/** Under the button and flush with its right edge; above it where there is no room below. */
function place() {
  const at = button.value!.getBoundingClientRect()
  // Its laid-out size: the opening animation does not change it.
  const { offsetWidth: width, offsetHeight: height } = menu.value!
  const up = at.bottom + height + GAP + EDGE > innerHeight
  position.value = {
    left: Math.max(EDGE, at.right - width),
    top: up ? Math.max(EDGE, at.top - height - GAP) : at.bottom + GAP,
    up,
  }
}

function close() {
  open.value = false
  button.value?.focus({ preventScroll: true })
}

function choose(action: MenuAction) {
  close()
  action.run()
}

const items = () => [...(menu.value?.querySelectorAll('button') ?? [])]

function onKey(event: KeyboardEvent) {
  const list = items()
  const at = list.indexOf(document.activeElement as HTMLButtonElement)
  const next = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: list.length - 1 }[event.key]
  if (event.key === 'Tab') return close()
  if (next === undefined) return
  event.preventDefault()
  list[(next + list.length) % list.length]?.focus()
}

useOverlay(open, close)
</script>

<template>
  <IconButton ref="trigger" :icon="icon" :label="name" aria-haspopup="menu" :aria-expanded="open" @click.stop="toggle" />
  <Teleport to="body">
    <div v-if="mounted" class="backdrop" :inert="!open" @pointerdown.self.prevent="close" @click.stop @contextmenu.prevent="close">
      <div
        ref="menu"
        class="menu tp-pop"
        :class="{ shown, up: position.up }"
        role="menu"
        :aria-label="name"
        :style="{ left: `${position.left}px`, top: `${position.top}px` }"
        @keydown="onKey"
      >
        <button v-for="action in actions" :key="action.key" type="button" role="menuitem" tabindex="-1" @click="choose(action)">
          <Icon :name="action.icon" :size="16" />
          {{ action.label }}
        </button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--tp-z-menu);
}

.menu {
  position: absolute;
  min-width: 190px;
  max-width: calc(100vw - 20px);
  padding: 6px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
  opacity: 0;
  transform: scale(0.9);
  transform-origin: 100% 0;
  transition:
    transform 0.3s var(--tp-spring),
    opacity 0.12s;
}

.up {
  transform-origin: 100% 100%;
}

.shown {
  opacity: 1;
  transform: none;
}

.menu button {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 36px;
  padding: 0 10px;
  border-radius: var(--tp-radius-m);
  font-size: 13.5px;
  white-space: nowrap;
}

.menu svg {
  color: var(--tp-text-muted);
}

.menu button:hover {
  background: var(--tp-soft);
}

.menu button:focus-visible {
  background: var(--tp-soft);
  outline-offset: -2px;
}

.menu button:active {
  background: var(--tp-soft-strong);
}

:root[data-motion='less'] .menu {
  transform: none;
}
</style>
