<script setup lang="ts">
import { onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'

import { onDownloadFinished } from '@/shared/native/downloads'
import { toastDone, toastError } from '@/shared/ui/toast'

/** In the desktop app, says where a download was saved: there is no browser download bar there. */
const { t } = useI18n()

const stop = onDownloadFinished((download) => {
  if (!download.ok) toastError(t('downloads.failed'))
  else if (download.name) toastDone(t('downloads.saved', { name: download.name }))
  else toastDone(t('downloads.savedSomewhere'))
})
onBeforeUnmount(stop)
</script>

<template>
  <span hidden />
</template>
