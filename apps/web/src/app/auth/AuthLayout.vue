<script setup lang="ts">
import { NCard } from 'naive-ui'

import { BUILD_VERSION, COPYRIGHT, LINKS, REPOSITORY } from '../about'
import BrandLogo from '../BrandLogo.vue'

/** Centered card with the logo, used by the login and first-run setup pages, above the copyright. */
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
    <footer class="auth-footer" data-testid="auth-footer">
      <span>ThingPrism v{{ BUILD_VERSION }}</span>
      <span aria-hidden="true">·</span>
      <a :href="LINKS.repository" target="_blank" rel="noopener noreferrer">github.com/{{ REPOSITORY }}</a>
      <span aria-hidden="true">·</span>
      <span>{{ COPYRIGHT }}</span>
    </footer>
  </main>
</template>

<style scoped>
.auth {
  min-height: 100vh;
  display: grid;
  place-items: center;
  align-content: center;
  gap: 20px;
  padding: calc(24px + env(safe-area-inset-top)) 16px calc(24px + env(safe-area-inset-bottom));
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

@media (max-width: 760px) {
  .auth-card :deep(.n-card__content) {
    padding: 28px 20px 24px;
  }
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

.auth-footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 4px 8px;
  color: var(--tp-text-muted);
  font-size: 13px;
  text-align: center;
}

.auth-footer a {
  color: inherit;
}

.auth-footer a:hover {
  color: var(--tp-primary);
}

:slotted(form) {
  margin-top: 28px;
}
</style>
