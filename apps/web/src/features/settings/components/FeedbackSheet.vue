<script setup lang="ts">
import { LINKS } from '@/app/about'
import { useWorkspace } from '@/app/useWorkspace'
import { useLogActions } from '@/features/logs/useLogActions'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/** 反馈问题: first the package that helps to find it, then the page to write it on. Nothing is sent by itself. */
const open = defineModel<boolean>('open', { required: true })
const { isAdmin } = useWorkspace()
const { exportLogs } = useLogActions()

function write() {
  openExternal(LINKS.issues)
  open.value = false
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('about.feedback')" :description="t('about.feedbackHow')">
    <SettingRow v-if="isAdmin" icon="up2" :title="t('about.package')" :description="t('about.packageHint')">
      <UiButton size="s" @click="exportLogs">{{ t('common.export') }}</UiButton>
    </SettingRow>
    <template #footer><UiButton kind="primary" icon="open" wide @click="write">{{ t('about.write') }}</UiButton></template>
  </Sheet>
</template>
