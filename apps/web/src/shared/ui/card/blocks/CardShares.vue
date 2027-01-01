<script setup lang="ts">
import { levelOf } from '../../levels'
import type { CardBlockOf } from '../types'

/** Several of a kind side by side, each as full as it is, and what they have together. */
defineProps<{ block: CardBlockOf<'shares'> }>()
</script>

<template>
  <div class="tp-card-shares" :class="block.total && levelOf(block.total.left)">
    <div v-if="block.total" class="line">
      <span class="tp-card-label">{{ block.total.label }}</span>
      <span class="tp-card-number">{{ block.total.left }}%</span>
    </div>
    <div class="parts" role="img" :aria-label="block.label">
      <span v-for="share in block.items" :key="share.key" :title="share.label" :style="{ '--color': share.color }"><i :style="{ width: `${share.size}%` }" /></span>
    </div>
  </div>
</template>
