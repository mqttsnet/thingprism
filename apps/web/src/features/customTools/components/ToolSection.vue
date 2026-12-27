<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useCustomTools } from '../api'
import { useCustomToolFlow } from '../flow'

/** The tools somebody added to a computer of their own; there only once there is one. */
const props = defineProps<{ deviceId: string }>()
const flow = useCustomToolFlow()
const tools = useCustomTools(() => props.deviceId)
</script>

<template>
  <DrawerSection v-if="tools.data.value?.length" :title="t('customTool.title')">
    <template #action><UiButton kind="link" icon="plus" @click="flow.open({ kind: 'add', deviceId })">{{ t('common.add') }}</UiButton></template>
    <SettingRow v-for="tool in tools.data.value" :key="tool.id" :title="tool.name" dense>
      <template #description><code>{{ tool.command }}</code></template>
      <UiButton kind="link" @click="flow.open({ kind: 'edit', deviceId, provider: tool.provider })">{{ t('common.change') }}</UiButton>
    </SettingRow>
  </DrawerSection>
</template>
