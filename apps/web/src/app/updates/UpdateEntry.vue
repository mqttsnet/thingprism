<script setup lang="ts">
import { watch } from 'vue'
import { useI18n } from 'vue-i18n'

import UiButton from '@/shared/ui/UiButton.vue'

import { promptOnce, useUpdateDialog, useUpdates } from './useUpdates'

/**
 * 有新版本 in the top bar, for super admins while a newer release is available (and not skipped). The
 * first time a browser sees a version, the 发现新版本 dialog opens by itself.
 */
const { status, available } = useUpdates()
const { t } = useI18n()
const dialog = useUpdateDialog()

watch(
  () => (available.value ? status.value?.latest?.version : undefined),
  (version) => {
    if (version && promptOnce(version)) dialog.show()
  },
  { immediate: true },
)
</script>

<template>
  <UiButton
    v-if="available && status?.latest"
    size="s"
    icon="up2"
    data-testid="update-entry"
    :title="t('updates.entry.tooltip', { version: status.latest.version })"
    @click="dialog.show()"
  >
    {{ t('updates.entry.label') }} {{ status.latest.version }}
  </UiButton>
</template>
