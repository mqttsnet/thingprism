<script setup lang="ts">
import { hasText, t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'

import { securityDetails, securitySource, type SecurityEvent } from './securityEvents'

/** Entries of the security log: one's own, or those of everybody for the super administrator. */
defineProps<{ events: readonly SecurityEvent[]; /** Whose entry it is. */ named?: boolean }>()
const emit = defineEmits<{ address: [ip: string] }>()

const actionText = ({ action, action_label: label }: SecurityEvent) => {
  const key = `securityEvent.action.${action}`
  return hasText(key) ? t(key) : label
}
</script>

<template>
  <ol>
    <li v-for="event in events" :key="event.id" data-testid="security-row">
      <time class="tp-sub tp-number" :datetime="event.created_at">{{ dateTimeText(event.created_at) }}</time>
      <span class="what">
        <b :class="{ 'tp-warn': event.failed }">{{ actionText(event) }}</b>
        <template v-if="named && event.email"> · {{ event.email }}</template>
        <span v-if="securityDetails(event)" class="tp-sub"> · {{ securityDetails(event) }}</span>
        <span v-if="event.actor_name && event.actor_id !== event.user_id" class="tp-sub"> · {{ t('securityEvent.by', { name: event.actor_name }) }}</span>
      </span>
      <button v-if="named && event.ip" type="button" class="tp-sub source" :title="t('securityEvent.onlyAddress')" @click="emit('address', event.ip)">
        {{ securitySource(event) }}
      </button>
      <span v-else class="tp-sub source">{{ securitySource(event) }}</span>
    </li>
  </ol>
</template>

<style scoped>
ol {
  margin: 0;
  padding: 0;
  list-style: none;
}

li {
  display: grid;
  grid-template-columns: 150px minmax(0, 1fr) auto;
  align-items: baseline;
  gap: 2px 14px;
  padding: 10px 0;
  border-bottom: 1px solid var(--tp-border);
}

li:last-child {
  border-bottom: 0;
}

.what {
  overflow-wrap: anywhere;
}

b {
  font-weight: 600;
}

.source {
  text-align: right;
}

button.source:hover {
  color: var(--tp-text);
  text-decoration: underline;
  text-underline-offset: 3px;
}

@media (max-width: 760px) {
  li {
    grid-template-columns: minmax(0, 1fr);
  }

  .source {
    text-align: left;
  }
}
</style>
