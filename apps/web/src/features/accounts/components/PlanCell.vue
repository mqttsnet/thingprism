<script setup lang="ts">
import { computed } from 'vue'

import { daysLeft, expiryText } from '@/shared/lib/time'

import type { Account } from '../api'
import { EXPIRY_WARN_DAYS } from '../state'

/** The subscription an account has, and when it ends. */
const props = defineProps<{ account: Account; now: Date }>()
const days = computed(() => daysLeft(props.account.expires_on, props.now))
</script>

<template>
  <span v-if="account.plan" class="plan">{{ account.plan }}</span>
  <div v-if="days !== null" class="tp-sub cell-nowrap" :class="{ 'tp-warn': days <= EXPIRY_WARN_DAYS }">{{ expiryText(days) }}</div>
</template>

<style scoped>
.plan {
  display: inline-block;
  padding: 1px 8px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft-strong);
  font-size: 11.5px;
  font-weight: 600;
}
</style>
