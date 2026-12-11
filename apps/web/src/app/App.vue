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
import { cssVariables, darkPalette, lightPalette, themeOverrides } from './theme'
import ServerNotice from './updates/ServerNotice.vue'

const appearance = useAppearance()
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
    <NMessageProvider>
      <!-- Toasts (new notifications, a server update) start under the 64px header, so the bell and the
           account menu stay reachable. -->
      <NNotificationProvider placement="top-right" :max="4" :container-style="{ top: '72px' }">
        <NDialogProvider>
          <RouterView />
          <ServerNotice />
        </NDialogProvider>
      </NNotificationProvider>
    </NMessageProvider>
  </NConfigProvider>
</template>
