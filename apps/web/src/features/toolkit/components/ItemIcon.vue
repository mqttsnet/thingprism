<script setup lang="ts">
import BrandLogo from '@/app/BrandLogo.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { ToolkitItem } from '../api'
import { iconOf } from '../kinds'

/** Our own server shows our own mark. */
defineProps<{ item: Pick<ToolkitItem, 'kind' | 'source' | 'builtin'> }>()
</script>

<template>
  <Tile :icon="iconOf(item)"><BrandLogo v-if="item.builtin" mark-only :height="22" /></Tile>
</template>
