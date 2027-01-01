<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import Icon from './Icon.vue'
import { currentToast, dismissToast, holdToast, type Toast } from './toast'
import { usePresence } from './usePresence'

/** Shows the line of ./toast.ts, once per page (App.vue). */
const { mounted, shown } = usePresence(computed(() => currentToast.value !== null))
// The words stay while the line leaves.
const last = ref<Toast | null>(null)
watch(currentToast, (toast) => toast && (last.value = toast), { immediate: true })

/**
 * Removing something takes the button away that was just pressed. Whoever works with the keyboard would
 * have to look for 撤销 from the top of the page, in six seconds: the focus goes there instead.
 */
const button = ref<HTMLButtonElement | null>(null)
let byKey = false
const key = () => void (byKey = true)
const pointer = () => void (byKey = false)
onMounted(() => {
  globalThis.addEventListener('keydown', key, true)
  globalThis.addEventListener('pointerdown', pointer, true)
})
onBeforeUnmount(() => {
  globalThis.removeEventListener('keydown', key, true)
  globalThis.removeEventListener('pointerdown', pointer, true)
})
watch(currentToast, async (toast) => {
  if (!toast?.action || !byKey) return
  await nextTick()
  if (document.activeElement === document.body) button.value?.focus({ preventScroll: true })
})

function act(toast: Toast) {
  toast.action?.run()
  // Unless pressing it said something new.
  if (currentToast.value?.id === toast.id) dismissToast()
}
</script>

<template>
  <Teleport to="body">
    <!-- Always there: what comes into it is read out, what appears together with it is not. -->
    <div aria-live="polite">
      <div
        v-if="mounted && last"
        class="toast"
        :class="{ shown }"
        :role="last.tone === 'error' ? 'alert' : 'status'"
        @pointerenter="holdToast(true)"
        @pointerleave="holdToast(false)"
        @focusin="holdToast(true)"
        @focusout="holdToast(false)"
      >
        <Icon v-if="last.tone === 'done'" name="check" :size="16" />
        <span>{{ last.text }}</span>
        <button v-if="last.action" ref="button" type="button" @click="act(last)">{{ last.action.label }}</button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.toast {
  position: fixed;
  bottom: 26px;
  left: 50%;
  z-index: var(--tp-z-toast);
  display: flex;
  align-items: center;
  gap: 10px;
  width: max-content;
  max-width: calc(100vw - 32px);
  padding: 10px 16px;
  border-radius: var(--tp-radius);
  background: var(--tp-text);
  color: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
  font-size: 13.5px;
  opacity: 0;
  /* In one property: next to transform, the build leaves translate out. */
  transform: translate(-50%, 20px) scale(0.96);
  transition:
    transform var(--tp-fling-time) var(--tp-fling),
    opacity 0.18s;
}

.shown {
  opacity: 1;
  transform: translate(-50%, 0);
}

button {
  flex: none;
  color: var(--tp-primary);
  font-weight: 600;
}

@media (max-width: 760px) {
  .toast {
    bottom: calc(env(safe-area-inset-bottom) + 64px);
  }
}
</style>
