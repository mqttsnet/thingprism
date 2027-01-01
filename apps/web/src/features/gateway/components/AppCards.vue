<script setup lang="ts">
import { CardGrid } from '@/shared/ui/card'

import type { GatewayApp } from '../api'
import { useAppCard } from '../useAppCard'

/** The connected applications as cards. */
const props = defineProps<{ apps: readonly GatewayApp[]; now: Date; editable: boolean }>()
const emit = defineEmits<{ open: [app: GatewayApp] }>()
const card = useAppCard(() => props)
</script>

<template>
  <CardGrid kind="app" :items="apps" :card="card" :opens="editable" testid="gateway-app" @open="(app) => emit('open', app)" />
</template>
