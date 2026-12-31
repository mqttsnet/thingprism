<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Backup } from '../api'

/** Putting a backup back on the server itself, where the page cannot do it: the commands, ready to copy. */
const props = defineProps<{ folder: string; lines: readonly string[] }>()
const item = defineModel<Backup | null>({ required: true })

const open = computed({ get: () => item.value !== null, set: (is) => is || (item.value = null) })
const text = computed(() => {
  const place = item.value?.kind === 'daily' ? `${props.folder}/daily` : props.folder
  return props.lines.join('\n').replaceAll('{file}', `${place}/${item.value?.name ?? ''}`)
})
</script>

<template>
  <Sheet v-model:open="open" :title="t('backups.command.title')" :description="item ? dateTimeText(item.at) : ''" :width="700">
    <CopyRow :name="t('backups.command.name')" :value="text" multiline />
    <p class="tp-sub">{{ t(lines.length > 1 ? 'backups.command.hint' : 'backups.command.hintPlain') }}</p>
    <template #footer>
      <UiButton kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
p {
  margin-top: 12px;
}
</style>
