<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'

import IconButton from '@/shared/ui/IconButton.vue'

/** One line at the right of the prism: what is there, how much is left, and the button for it. */
defineProps<{
  flow: string
  to: RouteLocationRaw
  name: string
  value: string
  /** Cannot be used now: it steps back, and its button stays in sight. */
  stuck?: boolean
  quiet?: boolean
  action?: { icon: string; label: string }
}>()
const emit = defineEmits<{ act: [] }>()
</script>

<template>
  <li class="row" :class="{ stuck, quiet: quiet || stuck }" :data-flow="flow">
    <RouterLink :to="to">
      <span class="sign"><slot name="sign" /></span>
      <span class="words">
        <b><slot name="icon" /><span class="tp-ellipsis">{{ name }}</span></b>
        <span class="tp-sub tp-number tp-ellipsis"><slot /></span>
      </span>
      <slot name="meter" />
      <span class="value tp-number">{{ value }}</span>
    </RouterLink>
    <IconButton v-if="action" :icon="action.icon" :label="action.label" class="act" @click="emit('act')" />
  </li>
</template>

<style scoped>
.row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 34px;
  align-items: center;
  gap: 4px;
  height: var(--account-row, 42px);
}

a {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr) 38% 46px;
  align-items: center;
  gap: 9px;
  height: 100%;
  color: inherit;
  text-decoration: none;
}

.sign {
  display: grid;
  place-items: center;
  color: var(--tp-text-muted);
}

.words {
  display: grid;
  min-width: 0;
}

b {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
}

.words .tp-sub {
  font-size: 12px;
  line-height: 1.35;
}

.value {
  font-size: 12.5px;
  text-align: right;
}

.quiet b,
.quiet .value {
  color: var(--tp-text-muted);
}

a:hover b {
  text-decoration: underline;
  text-decoration-color: var(--tp-text-faint);
  text-underline-offset: 3px;
}

.act {
  opacity: 0;
  transition: opacity 0.16s;
}

.row:hover .act,
.row:focus-within .act {
  opacity: 1;
}

.stuck .act {
  color: var(--tp-warning);
  opacity: 1;
}

@media (hover: none) {
  .act {
    opacity: 1;
  }
}

@container page (max-width: 62rem) {
  a {
    grid-template-columns: 22px minmax(0, 1fr) 30% 44px;
  }
}
</style>
