<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Halo from '@/shared/ui/Halo.vue'
import { covered, overlayDepth } from '@/shared/ui/overlays'
import UiButton from '@/shared/ui/UiButton.vue'

import type { WebView } from '../api'
import { embedded, onEmbedded, rectangleOf, whyNot } from '../embedded'

/**
 * Persistent stage for embedded official pages inside the desktop app. Kept mounted across tab switches so
 * changing tabs flips native webviews atomically (reveal new tab -> hide old tab) without tearing down or
 * flashing blank space underneath.
 */
const props = defineProps<{ view: WebView; icon?: string; inDialog?: boolean }>()
const emit = defineEmits<{ outside: [] }>()
const place = ref<HTMLElement>()
/** The view did not open: why, as far as it is known. */
const problem = ref<string | null>(null)
const detached = defineModel<boolean>('detached', { required: true })
const arrival = computed(() => embedded.arrival(props.view.id))

const cut = computed(() => props.view.state === 'cut')
/** A dialog-hosted view (e.g. sign-in sheet) stays visible until another overlay stacks above its sheet. */
const blockedByOverlay = computed(() => (props.inDialog ? overlayDepth.value > 1 : covered.value))
const visible = computed(() => !blockedByOverlay.value && !cut.value && !detached.value && problem.value === null && arrival.value !== 'silent')

async function showCurrent() {
  if (!place.value) return
  const targetId = props.view.id
  try {
    await embedded.show(targetId, rectangleOf(place.value))
  } catch (error) {
    if (props.view.id === targetId) problem.value = whyNot(error)
  }
}

async function bringBack() {
  if (place.value) await embedded.attach(props.view.id, rectangleOf(place.value))
  detached.value = false
}

let frame = 0
function follow() {
  if (frame || !place.value || detached.value) return
  frame = globalThis.requestAnimationFrame(() => {
    frame = 0
    if (place.value && !detached.value) void embedded.move(props.view.id, rectangleOf(place.value))
  })
}

const observer = new ResizeObserver(follow)
const stopHearing = onEmbedded((event) => {
  if (event.id === props.view.id && event.type === 'attached') detached.value = false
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
  if (!detached.value) embedded.leave(props.view.id)
})

// Switching tabs inside this persistent stage: swap views atomically without firing `leave()`.
watch(
  () => props.view.id,
  (nextId, prevId) => {
    if (nextId === prevId) return
    problem.value = null
    if (visible.value) void showCurrent()
    else if (prevId) void embedded.hide(prevId)
  },
)
watch(visible, (is) => {
  if (detached.value) {
    void embedded.hide(props.view.id)
    return
  }
  if (is) void showCurrent()
  else void embedded.hide(props.view.id)
})
watch(arrival, (is) => {
  if (is === 'here' && visible.value) void showCurrent()
})
</script>

<template>
  <div ref="place" class="place" :class="{ dialog: inDialog }" :aria-busy="arrival === 'waiting'">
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

.place.dialog {
  min-height: 520px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.place > * {
  max-width: 440px;
}
</style>
