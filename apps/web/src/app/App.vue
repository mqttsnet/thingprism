<script setup lang="ts">
import { darkTheme, dateZhCN, NConfigProvider, NDialogProvider, NMessageProvider, zhCN } from 'naive-ui'
import { computed, watchEffect } from 'vue'

import DialogHost from '@/shared/ui/DialogHost.vue'
import NoticeHost from '@/shared/ui/NoticeHost.vue'
import ToastHost from '@/shared/ui/ToastHost.vue'

import { useAppearance } from './appearance'
import DownloadNotice from './downloads/DownloadNotice.vue'
import { cssVariables, darkPalette, lightPalette, themeOverrides, withMoreContrast } from './theme'
import ServerNotice from './updates/ServerNotice.vue'

const appearance = useAppearance()

const palette = computed(() => {
  const plain = appearance.dark ? darkPalette : lightPalette
  return appearance.moreContrast ? withMoreContrast(plain, appearance.dark) : plain
})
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
    abstract
  >
    <NMessageProvider>
      <NDialogProvider>
        <ServerNotice />
        <DownloadNotice />
        <RouterView />
        <DialogHost />
        <NoticeHost />
        <ToastHost />
      </NDialogProvider>
    </NMessageProvider>
  </NConfigProvider>
</template>
