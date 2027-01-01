<script setup lang="ts">
import Icon from '../../Icon.vue'
import type { CardBlockOf } from '../types'

/** Something somebody has to know about it. */
defineProps<{ block: CardBlockOf<'note'> }>()
</script>

<template>
  <div class="tp-card-alert" :class="{ bad: block.bad }" :title="block.title"><Icon name="warn" :size="15" /><span>{{ block.text }}</span></div>
</template>
