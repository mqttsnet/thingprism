<script setup lang="ts">
import { computed } from 'vue'

import { errorText } from '../api/client'
import { t } from '../i18n/text'
import Icon from './Icon.vue'
import UiButton from './UiButton.vue'

/**
 * What a list shows before it has anything to show: that it is loading, or why it could not and how
 * to try again. Once there is data, a failed refresh keeps the old data on the page.
 */
interface QueryLike {
  data: { readonly value: unknown }
  error: { readonly value: unknown }
  isFetching: { readonly value: boolean }
  refetch: () => unknown
}

const props = defineProps<{ query: QueryLike; what: string }>()

const state = computed(() =>
  props.query.data.value !== undefined ? 'ready' : props.query.error.value && !props.query.isFetching.value ? 'failed' : 'loading',
)
</script>

<template>
  <slot v-if="state === 'ready'" />
  <div v-else class="state" :role="state === 'failed' ? 'alert' : 'status'">
    <template v-if="state === 'loading'">
      <Icon name="refresh" class="spin" />
      <span class="tp-visually-hidden">{{ t('ui.reading', { what }) }}</span>
    </template>
    <template v-else>
      <b>{{ t('ui.unreadable', { what }) }}</b>
      <p class="tp-sub">{{ errorText(query.error.value, t('ui.serverAway')) }}</p>
      <UiButton icon="refresh" @click="query.refetch()">{{ t('common.retry') }}</UiButton>
    </template>
  </div>
</template>

<style scoped>
.state {
  display: grid;
  justify-items: center;
  align-content: center;
  gap: 8px;
  margin: auto;
  padding: 40px 16px;
  color: var(--tp-text-muted);
  text-align: center;
}

b {
  color: var(--tp-text);
}

/* Fast answers show no spinner at all. */
.spin {
  opacity: 0;
  animation:
    tp-spin 1s linear infinite,
    tp-appear 0.2s 0.25s forwards;
}

@keyframes tp-appear {
  to {
    opacity: 1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .spin {
    opacity: 1;
  }
}
</style>
