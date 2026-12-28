<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'

/** One notification: what it is about, what happened, when, and whether it is new. */
defineProps<{ icon: string; title: string; detail?: string; when: string; unread?: boolean }>()
</script>

<template>
  <button type="button" class="row">
    <Tile :icon="icon" />
    <span class="words">
      <b>{{ title }}</b>
      <span class="tp-sub">{{ detail ? `${detail} · ${when}` : when }}</span>
    </span>
    <StatusDot v-if="unread" tone="warn" />
    <span v-if="unread" class="tp-visually-hidden">{{ t('notifications.unread') }}</span>
  </button>
</template>

<style scoped>
.row {
  display: grid;
  grid-template-columns: 34px 1fr auto;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 9px 8px;
  border-radius: var(--tp-radius);
}

.row:hover {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

.words {
  display: grid;
  min-width: 0;
}

b {
  font-weight: 600;
  line-height: 1.35;
}
</style>
