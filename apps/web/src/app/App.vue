<script setup lang="ts">
import { watchEffect } from 'vue'

import DialogHost from '@/shared/ui/DialogHost.vue'
import NoticeHost from '@/shared/ui/NoticeHost.vue'
import ToastHost from '@/shared/ui/ToastHost.vue'

import DownloadNotice from './downloads/DownloadNotice.vue'
import { useLanguage } from './language'
import { useLook } from './look'
import ServerNotice from './updates/ServerNotice.vue'

const look = useLook()
// The language chosen on any device is applied as soon as somebody is signed in, on every page.
useLanguage()
watchEffect(() => look.apply(document.documentElement))
</script>

<template>
  <ServerNotice />
  <DownloadNotice />
  <RouterView />
  <DialogHost />
  <NoticeHost />
  <ToastHost />
</template>
