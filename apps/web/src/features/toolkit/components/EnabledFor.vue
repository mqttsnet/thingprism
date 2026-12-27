<script setup lang="ts">
import { useVendors, type Provider } from '@/features/accounts/vendors'
import Icon from '@/shared/ui/Icon.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

/** 给谁用: one switch for each tool. */
defineProps<{ tools: readonly Provider[]; on: readonly string[]; fixed?: readonly string[]; disabled?: boolean }>()
const emit = defineEmits<{ change: [provider: string, on: boolean] }>()
const { providerIcon } = useVendors()
</script>

<template>
  <SettingRow v-for="tool in tools" :key="tool.id" :title="tool.name" dense>
    <template #title><span class="tool"><Icon :name="providerIcon(tool.id)" :size="16" />{{ tool.name }}</span></template>
    <UiSwitch :model-value="on.includes(tool.id)" :label="tool.name" :disabled="disabled || fixed?.includes(tool.id)" @update:model-value="(value) => emit('change', tool.id, value)" />
  </SettingRow>
</template>

<style scoped>
.tool {
  display: inline-flex;
  align-items: center;
  gap: 9px;
}
</style>
