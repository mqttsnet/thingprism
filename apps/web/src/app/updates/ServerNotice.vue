<script setup lang="ts">
import { IconPlugConnected, IconRefresh } from '@tabler/icons-vue'
import { NButton, useNotification } from 'naive-ui'
import { computed, h, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { BUILD_VERSION, releaseUrl } from '@/app/about'
import { probe, server } from '@/shared/api/server'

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

const notification = useNotification()
const { t } = useI18n()

onMounted(() => {
  document.addEventListener('visibilitychange', onVisible)
  globalThis.addEventListener('online', onVisible)
  const previous = versionJump(BUILD_VERSION, globalThis.localStorage)
  if (previous) {
    notification.success({
      title: t('updates.server.jumpTitle'),
      content: t('updates.server.jumpText', { from: previous, to: BUILD_VERSION }),
      duration: 12000,
      keepAliveOnHover: true,
      action: () =>
        h(
          NButton,
          { text: true, type: 'primary', tag: 'a', href: releaseUrl(BUILD_VERSION), target: '_blank', rel: 'noopener noreferrer' },
          { default: () => t('updates.server.jumpNotes') },
        ),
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
      <IconRefresh :size="18" stroke="1.8" class="icon" />
      <span>{{ t('updates.server.updated', { version: server.version }) }}</span>
      <NButton size="small" type="primary" @click="reload">{{ t('updates.server.reload') }}</NButton>
    </div>
    <div v-else-if="offline" class="server-notice warning" role="status" data-testid="server-offline">
      <IconPlugConnected :size="18" stroke="1.8" class="icon" />
      <span>{{ t('updates.server.offline') }}</span>
    </div>
  </Transition>
</template>

<style scoped>
.server-notice {
  position: fixed;
  /* Below the status bar and the notch of a phone; the inset is 0 elsewhere. */
  top: calc(12px + env(safe-area-inset-top));
  /* Centred by its margins, so a long text can use the whole width of a phone before it wraps. */
  left: 0;
  right: 0;
  z-index: 3000;
  display: flex;
  align-items: center;
  gap: 10px;
  width: max-content;
  max-width: calc(100vw - 32px);
  margin: 0 auto;
  padding: 8px 10px 8px 14px;
  box-sizing: border-box;
  border: 1px solid var(--tp-border);
  border-radius: 10px;
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  color: var(--tp-text);
  font-size: 14px;
}

.server-notice .icon {
  flex: none;
  color: var(--tp-primary);
}

.server-notice.warning {
  padding-right: 14px;
  background: var(--tp-warning-soft);
}

.server-notice.warning .icon {
  color: var(--tp-warning);
}

.notice-enter-active,
.notice-leave-active {
  transition:
    opacity 0.2s,
    transform 0.2s;
}

.notice-enter-from,
.notice-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}
</style>
