<script setup lang="ts">
import Icon from './Icon.vue'

/** An icon on its grey square: who or what a row is about. */
withDefaults(defineProps<{ icon?: string | null; size?: 's' | 'm' | 'l' }>(), { icon: undefined, size: 'm' })

const ICON_SIZE = { s: 16, m: 19, l: 23 }
</script>

<template>
  <span :class="['tile', size]">
    <slot><Icon :name="icon" :size="ICON_SIZE[size]" /></slot>
  </span>
</template>

<style scoped>
.tile {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: var(--tp-inset, var(--tp-soft));
}

.s {
  width: 30px;
  height: 30px;
  border-radius: 9px;
}

.l {
  width: 44px;
  height: 44px;
  border-radius: 13px;
}
</style>
