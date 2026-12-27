<script setup lang="ts">
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import Tile from '@/shared/ui/Tile.vue'

import type { Device } from '../api'

/** The tools found on a computer, once each. */
const props = defineProps<{ device: Device }>()
const { providerName, providerIcon } = useVendors()
const tools = computed(() => [...new Set(props.device.tools.map((tool) => tool.provider))])
const describe = (id: string) => {
  const versions = props.device.tools.filter((tool) => tool.provider === id && tool.version).map((tool) => tool.version)
  return [providerName(id), ...new Set(versions)].join(' ')
}
</script>

<template>
  <span class="tools">
    <Tile v-for="id in tools" :key="id" :icon="providerIcon(id) ?? 'run'" size="s" role="img" :aria-label="describe(id)" :title="describe(id)" />
  </span>
</template>

<style scoped>
.tools {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 5px;
}
</style>
