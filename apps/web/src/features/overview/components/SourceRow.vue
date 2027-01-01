<script setup lang="ts">
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { labelText, reasonText } from '@/shared/i18n/reasons'
import { hasText, t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Tile from '@/shared/ui/Tile.vue'

import type { Source } from '../activity'

/** Who uses an account now: a window, an application at the gateway, a chat that is open. */
const props = defineProps<{ source: Source; icon: string | null | undefined; /** Of the last minute. */ tokens: number; to: RouteLocationRaw | undefined }>()

const doing = computed(() => {
  const { kind, state, reason } = props.source
  const own = `overview.source.${kind}.${state}`
  const text = state === 'cut' && reason ? reasonText(reason) : t(hasText(own) ? own : `overview.source.${state}`)
  return props.tokens ? t('overview.source.rate', { doing: text, tokens: formatTokens(props.tokens) }) : text
})
const warn = computed(() => props.source.state === 'waiting' || props.source.state === 'cut')
const name = computed(() => (props.source.kind === 'chat' ? t('overview.source.chatOf', { name: props.source.name }) : labelText(props.source.name)))
</script>

<template>
  <component :is="to ? 'RouterLink' : 'div'" :to="to" class="source" :data-flow="source.id">
    <Tile :icon="icon" size="s" />
    <span class="words">
      <b class="tp-ellipsis">{{ name }}</b>
      <span class="tp-sub tp-number tp-ellipsis" :class="{ 'tp-warn': warn }">{{ doing }}</span>
    </span>
  </component>
</template>

<style scoped>
.source {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  height: var(--source-row, 48px);
  padding-right: 8px;
  border-radius: var(--tp-radius);
  color: inherit;
  text-decoration: none;
}

.words {
  display: grid;
  min-width: 0;
}

b {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
}

.words .tp-sub {
  font-size: 12px;
  line-height: 1.35;
}

a:hover b {
  text-decoration: underline;
  text-decoration-color: var(--tp-text-faint);
  text-underline-offset: 3px;
}
</style>
