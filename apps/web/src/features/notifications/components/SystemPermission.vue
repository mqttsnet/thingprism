<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { systemNotifications } from '@/shared/native/notifications'
import { currentShell, operatingSystem } from '@/shared/native/platform'
import Banner from '@/shared/ui/Banner.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDeviceNotifications } from '../device'

/**
 * Whether the system lets this app or browser show notifications, and the way to change it. It looks
 * again whenever somebody comes back from the settings of the system.
 */
const device = useDeviceNotifications()
const shell = currentShell()
const os = operatingSystem()

const state = computed(() => {
  if (shell === 'mobile') return 'phone'
  return device.support === 'supported' ? device.permission : device.support
})
/** What the system calls it. */
const centre = computed(() => t(shell === 'desktop' ? `notifications.device.centre.${os}` : 'notifications.device.centre.browser'))
const BUTTONLESS = new Set(['phone', 'insecure', 'unsupported', 'refused'])
const texts = computed(() => {
  const key = state.value === 'denied' && shell !== 'desktop' ? 'deniedBrowser' : state.value
  return { title: t(`notifications.device.${key}.title`), hint: t(`notifications.device.${key}.hint`, { origin: globalThis.location?.origin ?? '' }) }
})

const look = () => void device.check()
onMounted(() => {
  look()
  globalThis.addEventListener('focus', look)
})
onBeforeUnmount(() => globalThis.removeEventListener('focus', look))

const openSettings = () => attempt(systemNotifications.openSettings(), t('notifications.device.settingsFailed'))
</script>

<template>
  <p v-if="state === 'granted'" class="tp-sub fine" data-testid="notifications-allowed"><StatusDot tone="ok" /> {{ t('notifications.device.granted', { centre }) }}</p>
  <Banner v-else icon="bell" class="state" :data-state="state" data-testid="notifications-state">
    <b>{{ texts.title }}</b><br />
    <span class="tp-sub">{{ texts.hint }}</span>
    <template v-if="!BUTTONLESS.has(state)" #action>
      <UiButton v-if="state === 'default'" @click="device.request()">{{ t('notifications.device.allow') }}</UiButton>
      <UiButton v-else-if="shell === 'desktop'" @click="openSettings">{{ t('notifications.device.openSettings') }}</UiButton>
    </template>
  </Banner>
</template>

<style scoped>
.fine {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 2px 0 12px;
}

.state {
  margin-bottom: 14px;
}

.state :deep(b + br + .tp-sub) {
  margin-left: 0;
}
</style>
