<script setup lang="ts">
import { CardGrid } from '@/shared/ui/card'

import type { Device } from '../api'
import { useDeviceCard } from '../useDeviceCard'

/** The same computers as cards. */
const props = defineProps<{
  devices: readonly Device[]
  waiting: ReadonlyMap<string, number>
  now: Date
  current: string | null
  editable: boolean
}>()
const emit = defineEmits<{ open: [id: string] }>()
const card = useDeviceCard(() => props)
</script>

<template>
  <CardGrid kind="computer" :items="devices" :card="card" :current="current" opens testid="device-item" @open="(device) => emit('open', device.id)" />
</template>
