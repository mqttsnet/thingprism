<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Halo from '@/shared/ui/Halo.vue'
import { covered, overlayDepth } from '@/shared/ui/overlays'
import UiButton from '@/shared/ui/UiButton.vue'

import type { WebView } from '../api'
import { embedded, isValidBounds, onEmbedded, rectangleOf, whyNot } from '../embedded'

/**
 * Persistent stage for embedded official pages inside the desktop app. Kept continuously mounted across
 * tab switches (even while another tab is opening or an unopened account is selected) so flipping between
 * open chat tabs swaps native webviews atomically with zero teardown, zero flash, and zero DOM/scroll loss.
 */
const props = defineProps<{ view: WebView | undefined; icon?: string; inDialog?: boolean }>()
const emit = defineEmits<{ outside: [] }>()
const place = ref<HTMLElement>()
/** The view did not open: why, as far as it is known. */
const problem = ref<string | null>(null)
const detached = defineModel<boolean>('detached', { required: true })

const viewId = computed(() => props.view?.id)
const arrival = computed(() => (viewId.value ? embedded.arrival(viewId.value) : 'waiting'))
const cut = computed(() => props.view?.state === 'cut')
/** A dialog-hosted view (e.g. sign-in sheet) stays visible until another overlay stacks above its sheet. */
const blockedByOverlay = computed(() => (props.inDialog ? overlayDepth.value > 1 : covered.value))
const visible = computed(
  () => !!viewId.value && !blockedByOverlay.value && !cut.value && !detached.value && problem.value === null && arrival.value !== 'silent',
)

let frame = 0
let needsShow = false
function follow() {
  if (frame || !place.value || detached.value || !viewId.value || !visible.value) return
  frame = globalThis.requestAnimationFrame(() => {
    frame = 0
    if (!place.value || detached.value || !viewId.value || !visible.value) return
    const rect = rectangleOf(place.value)
    if (!isValidBounds(rect)) return
    if (needsShow) {
      needsShow = false
      void showCurrent()
    } else {
      void embedded.move(viewId.value, rect)
    }
  })
}

async function showCurrent() {
  const targetId = viewId.value
  if (!place.value || !targetId) return
  const rect = rectangleOf(place.value)
  if (!isValidBounds(rect)) {
    needsShow = true
    return
  }
  needsShow = false
  try {
    await embedded.show(targetId, rect)
  } catch (error) {
    if (viewId.value === targetId) problem.value = whyNot(error)
  }
}

async function bringBack() {
  if (!place.value || !viewId.value) return
  const rect = rectangleOf(place.value)
  if (isValidBounds(rect)) await embedded.attach(viewId.value, rect)
  detached.value = false
}

const observer = new ResizeObserver(follow)
const stopHearing = onEmbedded((event) => {
  if (viewId.value && event.id === viewId.value && event.type === 'attached') detached.value = false
})

onMounted(() => {
  if (place.value) observer.observe(place.value)
  globalThis.addEventListener('resize', follow)
  if (visible.value) void showCurrent()
})
onBeforeUnmount(() => {
  if (frame) globalThis.cancelAnimationFrame(frame)
  observer.disconnect()
  globalThis.removeEventListener('resize', follow)
  stopHearing()
  if (viewId.value && !detached.value) embedded.leave(viewId.value)
  else if (!viewId.value) void embedded.hideAll()
})

// Switching tabs inside this persistent stage: swap views atomically after DOM layout settles.
watch(
  viewId,
  (nextId, prevId) => {
    if (nextId === prevId) return
    problem.value = null
    if (!nextId) {
      needsShow = false
      void embedded.hideAll()
      return
    }
    if (visible.value) void showCurrent()
    else if (prevId) void embedded.hide(prevId)
  },
  { flush: 'post' },
)
watch(
  visible,
  (is) => {
    if (!viewId.value) {
      needsShow = false
      void embedded.hideAll()
      return
    }
    if (detached.value) {
      void embedded.hide(viewId.value)
      return
    }
    if (is) void showCurrent()
    else void embedded.hide(viewId.value)
  },
  { flush: 'post' },
)
watch(
  arrival,
  (is) => {
    if (is === 'here' && visible.value) void showCurrent()
  },
  { flush: 'post' },
)
</script>

<template>
  <div ref="place" class="place" :class="{ dialog: inDialog }" :aria-busy="arrival === 'waiting'">
    <template v-if="view">
      <Halo v-if="cut" icon="warn" state="bad" :title="t('chat.cut')" :description="reasonText(view.reason)" />
      <Halo v-else-if="arrival === 'silent'" icon="warn" state="bad" :title="t('chat.silent')" :description="t('chat.silentHint')">
        <UiButton kind="primary" icon="refresh" @click="embedded.retry(view.id)">{{ t('common.retry') }}</UiButton>
      </Halo>
      <Halo v-else-if="problem !== null" icon="warn" state="bad" :title="t('chat.notOpened')" :description="problem || undefined">
        <div class="actions">
          <UiButton kind="primary" icon="refresh" @click="problem = null">{{ t('common.retry') }}</UiButton>
          <UiButton icon="open" @click="emit('outside')">{{ t('chat.outside') }}</UiButton>
        </div>
      </Halo>
      <Halo v-else-if="detached" :icon="icon ?? 'window'" :title="t('chat.inWindow')" :description="t('chat.inWindowHint')">
        <UiButton icon="dockdown" @click="bringBack">{{ t('chat.bringBack') }}</UiButton>
      </Halo>
      <Halo v-else-if="arrival === 'waiting'" :icon="icon ?? 'chat'" state="running" :title="t('chat.opening')" />
    </template>
  </div>
</template>

<style scoped>
.place {
  display: grid;
  flex: 1;
  place-items: center;
  min-height: 0;
  padding: 24px;
}

/* Never more than the window has: the site would lie over what is around the sheet. */
.place.dialog {
  min-height: min(620px, calc(100dvh - 170px));
}

.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.place > * {
  max-width: 480px;
}
</style>
