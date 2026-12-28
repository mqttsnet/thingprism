<script setup lang="ts">
import Icon from './Icon.vue'

/** The large sign in the middle of a step: whose turn it is, whether it still runs, how it ended. */
defineProps<{ icon: string; state?: 'running' | 'good' | 'bad'; title: string; description?: string }>()
</script>

<template>
  <div class="step" role="status">
    <span class="halo" :class="state">
      <Icon :name="icon" :size="32" />
      <i v-if="state === 'running'" class="ring" />
    </span>
    <h2>{{ title }}</h2>
    <p v-if="description" class="tp-sub">{{ description }}</p>
    <slot />
  </div>
</template>

<style scoped>
.step {
  display: grid;
  gap: 8px;
  justify-items: center;
  padding: 14px 0 4px;
  text-align: center;
}

.halo {
  position: relative;
  display: grid;
  place-items: center;
  width: 72px;
  height: 72px;
  margin-bottom: 8px;
  border-radius: 50%;
  background: var(--tp-soft);
}

.good {
  background: var(--tp-success);
  color: var(--tp-surface);
}

.bad {
  color: var(--tp-warning);
}

.ring {
  position: absolute;
  inset: -7px;
  border: 2px solid var(--tp-border);
  border-top-color: var(--tp-secondary);
  border-radius: 50%;
  animation: turn 0.9s linear infinite;
}

h2 {
  font-size: 18px;
  font-weight: 640;
}

@keyframes turn {
  to {
    transform: rotate(1turn);
  }
}
</style>
