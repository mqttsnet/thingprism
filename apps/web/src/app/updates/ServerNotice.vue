<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { BUILD_VERSION, releaseUrl } from '@/app/about'
import { probe, server } from '@/shared/api/server'
import Icon from '@/shared/ui/Icon.vue'
import { showNotice } from '@/shared/ui/notices'
import UiButton from '@/shared/ui/UiButton.vue'

import { versionJump } from './versions'

/**
 * Keeps an open page in step with the server across an update:
 *
 * - the server answers with another version than this page was built as: offer to reload (the
 *   page's code may not match the new API, and its lazily loaded files are gone);
 * - requests stop reaching the server (it restarts for the update): say so, look every few seconds,
 *   and carry on by itself when it is back;
 * - the first page after an update says once which version it came from.
 */
const SHOW_OFFLINE_AFTER = 3000
const PROBE_EVERY = 3000

const updated = computed(() => Boolean(server.version && server.version !== BUILD_VERSION))
const offline = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined

function reload() {
  globalThis.location.reload()
}

async function lookAgain() {
  if (server.reachable) return
  if (!(await probe())) {
    if (server.lostAt && Date.now() - server.lostAt >= SHOW_OFFLINE_AFTER) offline.value = true
    timer = setTimeout(lookAgain, PROBE_EVERY)
  }
}

watch(
  () => server.reachable,
  (reachable) => {
    clearTimeout(timer)
    if (reachable) offline.value = false
    else timer = setTimeout(lookAgain, 500)
  },
)

function onVisible() {
  if (document.visibilityState === 'visible' && !server.reachable) {
    clearTimeout(timer)
    void lookAgain()
  }
}

const { t } = useI18n()

onMounted(() => {
  document.addEventListener('visibilitychange', onVisible)
  globalThis.addEventListener('online', onVisible)
  const previous = versionJump(BUILD_VERSION, globalThis.localStorage)
  if (previous) {
    showNotice({
      id: 'version',
      icon: 'prism',
      title: t('updates.server.jumpTitle'),
      text: t('updates.server.jumpText', { from: previous, to: BUILD_VERSION }),
      seconds: 12,
      actions: [
        {
          label: t('updates.server.jumpNotes'),
          run: () => globalThis.open(releaseUrl(BUILD_VERSION), '_blank', 'noopener,noreferrer'),
        },
      ],
    })
  }
})

onBeforeUnmount(() => {
  clearTimeout(timer)
  document.removeEventListener('visibilitychange', onVisible)
  globalThis.removeEventListener('online', onVisible)
})
</script>

<template>
  <Transition name="notice">
    <div v-if="updated" class="server-notice" role="status" data-testid="server-updated">
      <Icon name="refresh" />
      <span>{{ t('updates.server.updated', { version: server.version }) }}</span>
      <UiButton size="s" kind="ink" @click="reload">{{ t('updates.server.reload') }}</UiButton>
    </div>
    <div v-else-if="offline" class="server-notice warning" role="status" data-testid="server-offline">
      <Icon name="cloudoff" />
      <span>{{ t('updates.server.offline') }}</span>
    </div>
  </Transition>
</template>

<style scoped>
.server-notice {
  position: fixed;
  inset: calc(12px + env(safe-area-inset-top)) 0 auto;
  z-index: var(--tp-z-notice);
  display: flex;
  align-items: center;
  gap: 10px;
  width: max-content;
  max-width: calc(100vw - 32px);
  margin: 0 auto;
  padding: 8px 10px 8px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
}

.warning {
  padding-right: 14px;
  color: var(--tp-warning);
}

.notice-enter-active,
.notice-leave-active {
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    opacity 0.2s;
}

.notice-enter-from,
.notice-leave-to {
  opacity: 0;
  transform: translateY(-120%);
}
</style>
