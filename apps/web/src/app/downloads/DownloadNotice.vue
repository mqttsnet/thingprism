<script setup lang="ts">
import { useMessage } from 'naive-ui'
import { onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'

import { onDownloadFinished } from '@/shared/native/downloads'

/** In the desktop app, says where a download was saved: there is no browser download bar there. */
const message = useMessage()
const { t } = useI18n()

const stop = onDownloadFinished((download) => {
  if (!download.ok) message.error(t('downloads.failed'))
  else if (download.name) message.success(t('downloads.saved', { name: download.name }), { duration: 5000 })
  else message.success(t('downloads.savedSomewhere'), { duration: 5000 })
})
onBeforeUnmount(stop)
</script>

<template>
  <span hidden />
</template>
