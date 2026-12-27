<script setup lang="ts">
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
}
defineProps<{ lines: readonly ShortLine[]; empty: string }>()
</script>

<template>
  <ul v-if="lines.length">
    <li v-for="line in lines" :key="line.key" :class="{ plain: line.share === undefined }">
      <Icon :name="line.icon" :size="16" />
      <span class="tp-ellipsis">{{ line.name }}</span>
      <Meter v-if="line.share !== undefined" :value="line.share" :label="t('overview.shareOfMost', { name: line.name })" color="var(--tp-text-muted)" :height="5" />
      <b class="tp-number">{{ line.value }}</b>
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

li {
  display: grid;
  grid-template-columns: 18px minmax(64px, 30%) minmax(0, 1fr) 46px;
  align-items: center;
  gap: 9px;
  height: 22px;
  font-size: 13px;
}

.plain {
  grid-template-columns: 18px minmax(0, 1fr) auto;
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
