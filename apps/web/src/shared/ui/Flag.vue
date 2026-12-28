<script setup lang="ts">
import { computed } from 'vue'

import { countryName, flagUrl } from '../icons/flags'

/** A country's flag, named for screen readers. Without a drawing it shows the country's code. */
const props = withDefaults(defineProps<{ country: string | null | undefined; size?: 'xs' | 's' | 'l' }>(), { size: 's' })

const url = computed(() => flagUrl(props.country))
const name = computed(() => countryName(props.country))
</script>

<template>
  <img v-if="url" :src="url" :class="['flag', size]" :alt="name" :title="name" draggable="false" />
  <span v-else-if="country" :class="['flag', 'code', size]" role="img" :aria-label="name" :title="name">{{ country.toUpperCase() }}</span>
</template>

<style scoped>
.flag {
  display: inline-block;
  flex: none;
  object-fit: cover;
  width: 20px;
  height: 15px;
  border-radius: var(--tp-radius-xs);
  box-shadow: 0 0 0 1px var(--tp-border);
  vertical-align: -2px;
}

.xs {
  width: 15px;
  height: 11px;
  border-radius: var(--tp-radius-xs);
}

.l {
  width: 28px;
  height: 21px;
  border-radius: var(--tp-radius-xs);
}

.code {
  display: inline-grid;
  place-items: center;
  background: var(--tp-soft-strong);
  color: var(--tp-text-muted);
  font-size: 9px;
  font-weight: 600;
}
</style>
