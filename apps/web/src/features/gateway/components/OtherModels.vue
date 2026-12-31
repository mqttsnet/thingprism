<script setup lang="ts">
import { ref } from 'vue'

import { t } from '@/shared/i18n/text'
import UiButton from '@/shared/ui/UiButton.vue'

import { isTyped, type GatewayModel } from '../api'
import RouteSteps from './RouteSteps.vue'

/** Models that hold no conversation: there to be looked up, and out of the way until then. */
defineProps<{ models: readonly GatewayModel[] }>()
const open = ref(false)
</script>

<template>
  <section class="others">
    <UiButton kind="link" size="s" :icon="open ? 'down' : 'next'" :aria-expanded="open" @click="open = !open">
      {{ t('gateway.others') }} {{ models.length }}
    </UiButton>
    <template v-if="open">
      <p class="tp-sub">{{ t('gateway.othersHint') }}</p>
      <ul>
        <li v-for="model in models" :key="model.name">
          <span class="name tp-ellipsis" :title="model.name">{{ model.name }}</span>
          <span class="tp-sub">{{ [t(`gateway.makes.${model.makes}`), isTyped(model) ? t('gateway.typed') : ''].filter(Boolean).join(' · ') }}</span>
          <RouteSteps :steps="model.order.map((s) => ({ provider: s.provider, name: s.account_name }))" />
        </li>
      </ul>
    </template>
  </section>
</template>

<style scoped>
.others {
  margin: 14px 0 6px;
}

p {
  margin: 4px 0 8px;
}

li {
  display: grid;
  grid-template-columns: minmax(12em, 1fr) 13em minmax(0, auto);
  overflow: hidden;
  align-items: center;
  gap: 12px;
  min-height: 38px;
  border-top: 1px solid var(--tp-border);
}

.name {
  user-select: text;
}

@media (max-width: 760px) {
  li {
    grid-template-columns: minmax(8em, 1fr) auto minmax(0, auto);
  }
}
</style>
