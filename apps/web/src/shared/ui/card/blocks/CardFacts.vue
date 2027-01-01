<script setup lang="ts">
import { computed } from 'vue'

import Flag from '../../Flag.vue'
import Icon from '../../Icon.vue'
import type { CardBlockOf, CardFact } from '../types'

/** Short facts in a row, each with its sign. */
const props = defineProps<{ block: CardBlockOf<'facts'> }>()
const items = computed(() => props.block.items.filter((item): item is CardFact => !!item))
</script>

<template>
  <div class="tp-card-facts">
    <span v-for="(fact, n) in items" :key="n" :class="{ warn: fact.warn }" :title="fact.title">
      <Flag v-if="fact.flag" :country="fact.flag" size="xs" />
      <Icon v-else-if="fact.icon" :name="fact.icon" :size="14" />
      <b>{{ fact.text }}</b>
      <em v-if="fact.more">{{ fact.more }}</em>
    </span>
  </div>
</template>
