<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import { inDesktopApp, pickFolder } from '@/shared/native/desktop'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/** The folder a window works in: typed, or picked in the system's dialog when it is on this computer. */
defineProps<{ error?: string | null; pickable: boolean }>()
const model = defineModel<string>({ required: true })

async function pick() {
  const folder = await pickFolder(t('windows.folder'), model.value || undefined).catch(() => null)
  if (folder) model.value = folder
}
</script>

<template>
  <div class="folder">
    <TextField v-model="model" :label="t('windows.where')" :placeholder="t('windows.folderExample')" :error="error" autocomplete="off" mono />
    <UiButton v-if="pickable && inDesktopApp()" icon="folder" @click="pick">{{ t('windows.browse') }}</UiButton>
  </div>
</template>

<style scoped>
.folder {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

.folder > :first-child {
  flex: 1;
}
</style>
