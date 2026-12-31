<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useTransferFlow } from '@/features/transfer/transferFlow'
import { t } from '@/shared/i18n/text'
import OptionList from '@/shared/ui/OptionList.vue'
import Sheet from '@/shared/ui/Sheet.vue'

import { useCcSwitch } from '../ccSwitch'
import ImportCcSwitch from './ImportCcSwitch.vue'
import ImportExisting from './ImportExisting.vue'
import ImportKeys from './ImportKeys.vue'

/** 导入: accounts already signed in on a computer, many API keys at once, a file from another computer, or CC Switch. */
type Way = 'scan' | 'keys' | 'file' | 'cc-switch'
const open = defineModel<boolean>('open', { required: true })
const way = ref<Exclude<Way, 'file'> | null>(null)
watch(open, (is) => is && (way.value = null))
const transfer = useTransferFlow()
const ccSwitch = useCcSwitch(open)

const ways = computed(() => {
  const all: { value: Way; icon: string; label: string; hint: string }[] = [
    { value: 'scan', icon: 'radar', label: t('accounts.importing.scan'), hint: t('accounts.importing.scanHint') },
    { value: 'keys', icon: 'copy', label: t('accounts.importing.keys'), hint: t('accounts.importing.keysHint') },
    { value: 'file', icon: 'file', label: t('accounts.importing.file'), hint: t('accounts.importing.fileHint') },
  ]
  // Last: it comes when the computers have answered, and must not move what somebody is about to press.
  if (ccSwitch.places.value.length)
    all.push({ value: 'cc-switch', icon: 'key', label: t('accounts.importing.ccSwitch'), hint: t('accounts.importing.ccSwitchHint', { count: ccSwitch.count.value }) })
  return all
})

function choose(value: Way) {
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
      :options="ways"
      @choose="choose"
    />
    <ImportExisting v-else-if="way === 'scan'" @done="open = false" />
    <ImportCcSwitch v-else-if="way === 'cc-switch'" :places="ccSwitch.places.value" @done="open = false" />
    <ImportKeys v-else @done="open = false" />
  </Sheet>
</template>
