<script setup lang="ts">
import { computed } from 'vue'

import { locale, t } from '@/shared/i18n/text'
import { rem } from '@/shared/lib/rem'

import { BUILD_VERSION, COPYRIGHT, LINKS, REPOSITORY } from '../about'
import BrandLogo from '../BrandLogo.vue'
import { useLanguage } from '../language'

/**
 * The card of every page outside a workspace: sign-in, setup, registration, an invitation. The
 * language can be changed here too, before anybody is signed in.
 */
defineProps<{ title: string; subtitle?: string; width?: number }>()
const language = useLanguage()
const other = computed(() => (locale.value === 'en' ? ({ id: 'zh-CN', name: '简体中文' } as const) : ({ id: 'en', name: 'English' } as const)))
</script>

<template>
  <main class="auth">
    <section class="card" :style="{ maxWidth: rem(width ?? 420) }">
      <BrandLogo :height="40" class="logo" />
      <h1>{{ title }}</h1>
      <p v-if="subtitle" class="tp-sub subtitle">{{ subtitle }}</p>
      <slot />
    </section>
    <footer class="tp-sub" data-testid="auth-footer">
      <button type="button" :lang="other.id" :aria-label="t('auth.language', { language: other.name })" @click="language.choose(other.id)">{{ other.name }}</button>
      <span aria-hidden="true">·</span>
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
  display: grid;
  place-items: center;
  align-content: center;
  gap: 22px;
  min-height: 100dvh;
  padding: calc(24px + env(safe-area-inset-top)) 16px calc(24px + env(safe-area-inset-bottom));
}

.card {
  width: 100%;
  padding: 34px 32px 30px;
  border-radius: var(--tp-radius-sheet);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
}

.logo {
  display: block;
  margin: 0 auto 22px;
}

h1 {
  font-size: 21px;
  font-weight: 650;
  letter-spacing: -0.02em;
  text-align: center;
}

.subtitle {
  margin-top: 6px;
  text-align: center;
}

footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 4px 8px;
}

footer a {
  color: inherit;
  text-decoration: none;
}

footer a:hover,
footer button:hover {
  color: var(--tp-text);
}

@media (max-width: 760px) {
  .card {
    padding: 28px 20px 24px;
  }
}
</style>
