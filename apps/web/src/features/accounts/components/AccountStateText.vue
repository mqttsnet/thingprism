<script setup lang="ts">
import { computed } from 'vue'

import StatusDot from '@/shared/ui/StatusDot.vue'

import type { Account } from '../api'
import { accountState, stateText, type StateContext } from '../state'

/** How an account is doing, as a coloured dot and the word for it. */
const props = defineProps<{ account: Account; context: StateContext }>()
const state = computed(() => accountState(props.account, props.context))
</script>

<template>
  <span class="state"><StatusDot :tone="state.tone" /> {{ stateText(state, account) }}</span>
</template>

<style scoped>
.state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
</style>
