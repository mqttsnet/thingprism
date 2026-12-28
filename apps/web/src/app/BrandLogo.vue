<script setup lang="ts">
import { computed } from 'vue'

import logoDark from '@/assets/brand/logo-dark.svg'
import logo from '@/assets/brand/logo.svg'
import mark from '@/assets/brand/mark.svg'

import { useLook } from './look'

/** The ThingPrism lockup, or only the prism mark. Picks the light or dark lockup itself. */
const props = defineProps<{ markOnly?: boolean; height?: number }>()

const look = useLook()
const src = computed(() => (props.markOnly ? mark : look.dark ? logoDark : logo))
</script>

<template>
  <img :src="src" alt="ThingPrism" :style="{ height: `${(height ?? 32) / 16}rem`, width: 'auto' }" draggable="false" />
</template>
