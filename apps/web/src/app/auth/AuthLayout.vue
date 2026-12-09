<script setup lang="ts">
import { NCard } from 'naive-ui'

import BrandLogo from '../BrandLogo.vue'

/** Centered card with the logo, used by the login and first-run setup pages. */
defineProps<{ title: string; subtitle?: string; width?: number }>()
</script>

<template>
  <main class="auth">
    <NCard class="auth-card" :style="{ maxWidth: `${width ?? 450}px` }">
      <div class="auth-logo"><BrandLogo :height="36" /></div>
      <h1>{{ title }}</h1>
      <p v-if="subtitle" class="tp-muted">{{ subtitle }}</p>
      <slot />
    </NCard>
  </main>
</template>

<style scoped>
.auth {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 24px 16px;
  background:
    radial-gradient(640px circle at 0% 0%, var(--tp-primary-soft), transparent 70%),
    radial-gradient(640px circle at 100% 100%, var(--tp-secondary-soft), transparent 70%),
    var(--tp-page);
}

.auth-card {
  width: 100%;
}

.auth-card :deep(.n-card__content) {
  padding: 36px 32px 32px;
}

.auth-logo {
  display: flex;
  justify-content: center;
  margin-bottom: 28px;
}

h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  text-align: center;
  color: var(--tp-text);
}

p {
  margin: 6px 0 0;
  text-align: center;
  line-height: 1.6;
}

:slotted(form) {
  margin-top: 28px;
}
</style>
