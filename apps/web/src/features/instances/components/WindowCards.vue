<script setup lang="ts">
import { CardGrid } from '@/shared/ui/card'

import type { Instance } from '../api'
import { useWindowCard } from '../useWindowCard'
import BindingButton from './BindingButton.vue'
import WindowButtons from './WindowButtons.vue'

/** The same work windows as cards. */
const props = defineProps<{ windows: readonly Instance[]; now: Date; editable: boolean; pointed?: string | null }>()
const emit = defineEmits<{ edit: [window: Instance] }>()
const card = useWindowCard(() => props.now)
const mine = (window: Instance) => props.editable && window.mine
</script>

<template>
  <CardGrid kind="window" :items="windows" :card="card" :current="pointed" :opens="mine" :attrs="(window) => ({ 'data-window': window.id })" @open="(window) => emit('edit', window)">
    <template #block-binding="{ item }"><BindingButton :window="item" :editable="mine(item)" class="binding" /></template>
    <template #actions="{ item }"><WindowButtons v-if="mine(item)" :window="item" /></template>
  </CardGrid>
</template>

<style scoped>
.binding {
  max-width: none;
}
</style>
