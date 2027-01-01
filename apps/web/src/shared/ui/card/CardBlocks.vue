<script setup lang="ts">
import './card.css'

import { computed } from 'vue'

import { tintOf } from '../../icons/tints'
import { BLOCKS } from './blocks'
import type { CardBlock } from './types'

/**
 * The parts of a card one below the other. A card draws its own with it; somewhere else, such as in a panel,
 * `icon` says in whose colours.
 */
const props = defineProps<{
  blocks: readonly (CardBlock | false | null | undefined)[]
  /** Whose they are, for a screen reader. */
  name: string
  /** A logo by its name, or `#rrggbb`. Left out inside of a card, which has its colours already. */
  icon?: string | null
}>()

const shown = computed(() => props.blocks.filter((block): block is CardBlock => !!block))
const tint = computed(() => (props.icon === undefined ? null : tintOf(props.icon)))
</script>

<template>
  <div :class="tint ? 'tp-card-tinted' : 'tp-card-blocks'" :style="tint ? { '--tp-card-tint-light': tint.light, '--tp-card-tint-dark': tint.dark } : undefined">
    <template v-for="(block, n) in shown" :key="n">
      <div v-if="block.type === 'slot'" class="tp-card-block"><slot :name="`block-${block.name}`" /></div>
      <div v-else-if="block.type === 'custom'" class="tp-card-block"><component :is="block.component" v-bind="block.props" /></div>
      <component :is="BLOCKS[block.type]" v-else class="tp-card-block" :block="block" v-bind="block.type === 'meters' ? { name } : {}" />
    </template>
  </div>
</template>
