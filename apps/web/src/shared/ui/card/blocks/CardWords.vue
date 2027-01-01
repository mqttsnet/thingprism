<script setup lang="ts">
import type { CardBlockOf } from '../types'

/** What it is, in two lines. */
defineProps<{ block: CardBlockOf<'words'> }>()
</script>

<template>
  <p class="tp-card-words" :title="block.text">{{ block.text }}</p>
</template>
