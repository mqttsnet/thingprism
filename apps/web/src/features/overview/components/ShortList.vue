<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import Meter from '@/shared/ui/Meter.vue'

/** A few lines of the statistics: whose, how much of the largest one, and the value. */
export interface ShortLine {
  key: string
  icon: string | null | undefined
  name: string
  value: string
  /** Percent of the largest one; without it there is no bar. */
  share?: number
  /** Optional colour for the share bar (defaults to subtle muted ink). */
  color?: string
  /** Optional navigation target so users can jump straight to that account. */
  to?: RouteLocationRaw
}
defineProps<{ lines: readonly ShortLine[]; empty: string }>()
</script>

<template>
  <ul v-if="lines.length">
    <li v-for="line in lines" :key="line.key">
      <component :is="line.to ? 'RouterLink' : 'div'" :to="line.to" class="row" :class="{ plain: line.share === undefined }">
        <Icon :name="line.icon" :size="16" />
        <span class="name tp-ellipsis">{{ line.name }}</span>
        <Meter
          v-if="line.share !== undefined"
          :value="line.share"
          :label="t('overview.shareOfMost', { name: line.name })"
          :color="line.color ?? 'var(--tp-text-muted)'"
          :height="5"
        />
        <b class="tp-number">{{ line.value }}</b>
      </component>
    </li>
  </ul>
  <p v-else class="tp-sub">{{ empty }}</p>
</template>

<style scoped>
ul {
  margin: 0;
  padding: 0;
  list-style: none;
}

.row {
  display: grid;
  grid-template-columns: 18px minmax(64px, 30%) minmax(0, 1fr) 46px;
  align-items: center;
  gap: 9px;
  height: 24px;
  color: inherit;
  font-size: 13px;
  text-decoration: none;
}

.plain {
  grid-template-columns: 18px minmax(0, 1fr) auto;
}

a.row:hover .name {
  text-decoration: underline;
  text-decoration-color: var(--tp-text-faint);
  text-underline-offset: 3px;
}

b {
  font-weight: 500;
  text-align: right;
  white-space: nowrap;
}

.plain b {
  color: var(--tp-text-muted);
}
</style>
