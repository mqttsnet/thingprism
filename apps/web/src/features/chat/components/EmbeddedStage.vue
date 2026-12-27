<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Halo from '@/shared/ui/Halo.vue'
import { covered } from '@/shared/ui/overlays'
import UiButton from '@/shared/ui/UiButton.vue'

import type { WebView } from '../api'
import { embedded, onEmbedded, rectangleOf, whyNot } from '../embedded'

/**
 * The place of an official page inside the desktop app. The page lies above ours, so it is hidden while a
 * dialog or menu is open, while its proxy is down, and when another account is looked at. It stays alive
 * all the while: what somebody was typing is still there.
 */
const props = defineProps<{ view: WebView; icon?: string }>()
const emit = defineEmits<{ outside: [] }>()
const place = ref<HTMLElement>()
/** The view did not open: why, as far as it is known. */
const problem = ref<string | null>(null)
/** It opened, and nothing came. */
const silent = ref(false)
const loading = ref(true)
const detached = defineModel<boolean>('detached', { required: true })

const cut = computed(() => props.view.state === 'cut')
const visible = computed(() => !covered.value && !cut.value && !detached.value && problem.value === null && !silent.value)

async function open() {
  problem.value = null
  if (!place.value) return
  try {
    await embedded.show(props.view.id, rectangleOf(place.value))
    if (!visible.value) await embedded.hide(props.view.id)
  } catch (error) {
    problem.value = whyNot(error)
  }
}

async function tryAgain() {
  silent.value = false
  await embedded.reload(props.view.id)
}

async function bringBack() {
  if (place.value) await embedded.attach(props.view.id, rectangleOf(place.value))
  detached.value = false
}

const follow = () => place.value && !detached.value && void embedded.move(props.view.id, rectangleOf(place.value))
const observer = new ResizeObserver(follow)
const stopHearing = onEmbedded((event) => {
  if (event.id !== props.view.id) return
  if (event.type === 'state') {
    loading.value = event.loading === true
    silent.value = event.failed === true
  }
  if (event.type === 'attached') detached.value = false
})

onMounted(() => {
  if (place.value) observer.observe(place.value)
  globalThis.addEventListener('resize', follow)
  if (!detached.value) void open()
})
onBeforeUnmount(() => {
  observer.disconnect()
  globalThis.removeEventListener('resize', follow)
  stopHearing()
  if (!detached.value) void embedded.hide(props.view.id)
})
watch(visible, (is) => {
  if (detached.value) return
  if (is) void open()
  else void embedded.hide(props.view.id)
})
</script>

<template>
  <div ref="place" class="place" :aria-busy="loading">
    <Halo v-if="cut" icon="warn" state="bad" :title="t('chat.cut')" :description="reasonText(view.reason)" />
    <Halo v-else-if="silent" icon="warn" state="bad" :title="t('chat.silent')" :description="t('chat.silentHint')">
      <UiButton kind="primary" icon="refresh" @click="tryAgain">{{ t('common.retry') }}</UiButton>
    </Halo>
    <Halo v-else-if="problem !== null" icon="warn" state="bad" :title="t('chat.notOpened')" :description="problem || undefined">
      <div class="actions">
        <UiButton kind="primary" icon="refresh" @click="open">{{ t('common.retry') }}</UiButton>
        <UiButton icon="open" @click="emit('outside')">{{ t('chat.outside') }}</UiButton>
      </div>
    </Halo>
    <Halo v-else-if="detached" :icon="icon ?? 'window'" :title="t('chat.inWindow')" :description="t('chat.inWindowHint')">
      <UiButton icon="dockdown" @click="bringBack">{{ t('chat.bringBack') }}</UiButton>
    </Halo>
    <Halo v-else :icon="icon ?? 'chat'" state="running" :title="t('chat.opening')" />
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
