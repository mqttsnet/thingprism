<script setup lang="ts">
import type { CardBlockOf } from '../types'

/** Several of a kind side by side, each as full as it is. */
defineProps<{ block: CardBlockOf<'shares'> }>()
</script>

<template>
  <div class="tp-card-shares" role="img" :aria-label="block.label">
    <span v-for="share in block.items" :key="share.key" :title="share.label" :style="{ '--color': share.color }"><i :style="{ width: `${share.size}%` }" /></span>
  </div>
</template>
