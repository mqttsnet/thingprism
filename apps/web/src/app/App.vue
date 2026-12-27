<script setup lang="ts">
import { darkTheme, dateEnUS, dateZhCN, enUS, NConfigProvider, NDialogProvider, NMessageProvider, zhCN } from 'naive-ui'
import { computed, watchEffect } from 'vue'

import { locale } from '@/shared/i18n/text'
import DialogHost from '@/shared/ui/DialogHost.vue'
import NoticeHost from '@/shared/ui/NoticeHost.vue'
import ToastHost from '@/shared/ui/ToastHost.vue'

import DownloadNotice from './downloads/DownloadNotice.vue'
import { useLanguage } from './language'
import { useLook } from './look'
import { CORNER_SCALE } from './look/options'
import { themeOverrides } from './theme'
import ServerNotice from './updates/ServerNotice.vue'

const look = useLook()
// The language chosen on any device is applied as soon as somebody is signed in, on every page.
useLanguage()

/** Naive UI writes its own sizes into the page, so it is told how large and how round. */
const overrides = computed(() =>
  themeOverrides(look.palette, { scale: look.look.size / 100, corner: CORNER_SCALE[look.look.corners] }),
)

watchEffect(() => look.apply(document.documentElement))
</script>

<template>
  <NConfigProvider
    :theme="look.dark ? darkTheme : null"
    :theme-overrides="overrides"
    :locale="locale === 'en' ? enUS : zhCN"
    :date-locale="locale === 'en' ? dateEnUS : dateZhCN"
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
