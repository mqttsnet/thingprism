<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import { inDesktopApp, pickFolder } from '@/shared/native/desktop'
import Segmented from '@/shared/ui/Segmented.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/**
 * The folder a window works in: typed, or picked in the system's dialog when it is on this computer.
 * A new window can also do without: it gets a temporary one.
 */
defineProps<{ error?: string | null; pickable: boolean; canBeTemporary: boolean }>()
const model = defineModel<string>({ required: true })
const temporary = defineModel<boolean>('temporary', { required: true })

async function pick() {
  const folder = await pickFolder(t('windows.folder'), model.value || undefined).catch(() => null)
  if (folder) model.value = folder
}
</script>

<template>
  <div v-if="canBeTemporary" class="where">
    <p class="tp-sub">{{ t('windows.where') }}</p>
    <Segmented
      :model-value="temporary ? 'temporary' : 'folder'"
      fill
      :label="t('windows.where')"
      :options="[
        { value: 'folder', label: t('windows.temporary.folder') },
        { value: 'temporary', label: t('windows.temporary.none') },
      ]"
      @update:model-value="temporary = $event === 'temporary'"
    />
  </div>
  <p v-if="temporary" class="tp-sub hint">{{ t('windows.temporary.hint') }}</p>
  <div v-else class="folder" :class="{ below: canBeTemporary }">
    <TextField
      v-model="model"
      :label="t('windows.folder')"
      :hide-label="canBeTemporary"
      :placeholder="t('windows.folderExample')"
      :error="error"
      autocomplete="off"
      mono
    />
    <UiButton v-if="pickable && inDesktopApp()" icon="folder" @click="pick">{{ t('windows.browse') }}</UiButton>
  </div>
</template>

<style scoped>
.where {
  margin-top: 14px;
}

.where p {
  margin-bottom: 5px;
  font-size: 12.5px;
}

.hint {
  margin-top: 8px;
}

.folder {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

.folder > :first-child {
  flex: 1;
}

.below {
  margin-top: -6px;
}
</style>
