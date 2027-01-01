<script setup lang="ts">
import { computed } from 'vue'

import Icon from '../../Icon.vue'
import type { CardBlockOf } from '../types'

/** Who belongs to it, as a few logos that overlap. */
const props = defineProps<{ block: CardBlockOf<'logos'> }>()
const shown = computed(() => props.block.items.slice(0, props.block.shown ?? 5))
const rest = computed(() => props.block.items.length - shown.value.length)
</script>

<template>
  <div class="tp-card-logos">
    <span v-if="shown.length">
      <i v-for="item in shown" :key="item.key" role="img" :aria-label="item.label" :title="item.label"><Icon :name="item.icon" :size="14" /></i>
      <i v-if="rest > 0">+{{ rest }}</i>
    </span>
    <span v-if="block.text" class="tp-ellipsis">{{ block.text }}</span>
  </div>
</template>
