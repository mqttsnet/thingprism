<script setup lang="ts">
import { ref, watch } from 'vue'

import { useTransferFlow } from '@/features/transfer/transferFlow'
import { t } from '@/shared/i18n/text'
import OptionList from '@/shared/ui/OptionList.vue'
import Sheet from '@/shared/ui/Sheet.vue'

import ImportExisting from './ImportExisting.vue'
import ImportKeys from './ImportKeys.vue'

/** 导入: accounts already signed in on a computer, many API keys at once, or a file from another computer. */
const open = defineModel<boolean>('open', { required: true })
const way = ref<'scan' | 'keys' | null>(null)
watch(open, (is) => is && (way.value = null))
const transfer = useTransferFlow()

function choose(value: 'scan' | 'keys' | 'file') {
  if (value !== 'file') return void (way.value = value)
  open.value = false
  transfer.openImport()
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('accounts.importing.title')" :description="t('accounts.importing.description')" :width="740">
    <OptionList
      v-if="!way"
      :label="t('accounts.importing.title')"
      :options="[
        { value: 'scan', icon: 'radar', label: t('accounts.importing.scan'), hint: t('accounts.importing.scanHint') },
        { value: 'keys', icon: 'copy', label: t('accounts.importing.keys'), hint: t('accounts.importing.keysHint') },
        { value: 'file', icon: 'file', label: t('accounts.importing.file'), hint: t('accounts.importing.fileHint') },
      ]"
      @choose="choose"
    />
    <ImportExisting v-else-if="way === 'scan'" @done="open = false" />
    <ImportKeys v-else @done="open = false" />
  </Sheet>
</template>
