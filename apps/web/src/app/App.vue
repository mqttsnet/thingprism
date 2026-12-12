<script setup lang="ts">
import {
  darkTheme,
  dateZhCN,
  NConfigProvider,
  NDialogProvider,
  NGlobalStyle,
  NMessageProvider,
  NNotificationProvider,
  zhCN,
} from 'naive-ui'
import { computed, watchEffect } from 'vue'

import { useAppearance } from './appearance'
import DownloadNotice from './downloads/DownloadNotice.vue'
import { usePhone } from './phone/platform'
import { cssVariables, darkPalette, lightPalette, themeOverrides } from './theme'
import ServerNotice from './updates/ServerNotice.vue'

const appearance = useAppearance()
const phone = usePhone()

/*
 * Toasts (new notifications, a server update) start under the 64px header on a desktop, so the bell
 * and the account menu stay reachable. On a phone, messages drop from under the status bar and the
 * notch, and notifications from under the navigation bar (PhoneShell: 44px), across the screen.
 */
const messageStyle = computed(() => (phone.value ? { top: 'calc(env(safe-area-inset-top) + 6px)' } : undefined))
const notificationPlacement = computed(() => (phone.value ? 'top' : 'top-right'))
const notificationStyle = computed(() => ({ top: phone.value ? 'calc(env(safe-area-inset-top) + 52px)' : '72px' }))
const palette = computed(() => (appearance.dark ? darkPalette : lightPalette))
const overrides = computed(() => themeOverrides(palette.value))

watchEffect(() => {
  const root = document.documentElement
  root.dataset.theme = appearance.dark ? 'dark' : 'light'
  root.style.colorScheme = appearance.dark ? 'dark' : 'light'
  for (const [name, value] of Object.entries(cssVariables(palette.value))) root.style.setProperty(name, value)
})
</script>

<template>
  <NConfigProvider
    :theme="appearance.dark ? darkTheme : null"
    :theme-overrides="overrides"
    :locale="zhCN"
    :date-locale="dateZhCN"
  >
    <NGlobalStyle />
    <NMessageProvider :container-style="messageStyle">
      <NNotificationProvider :placement="notificationPlacement" :max="4" :container-style="notificationStyle">
        <NDialogProvider>
          <RouterView />
          <ServerNotice />
          <DownloadNotice />
        </NDialogProvider>
      </NNotificationProvider>
    </NMessageProvider>
  </NConfigProvider>
</template>
