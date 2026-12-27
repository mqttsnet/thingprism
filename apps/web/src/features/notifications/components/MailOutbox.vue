<script setup lang="ts">
import { reasonText } from '@/shared/i18n/reasons'
import { hasText, t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'
import AsyncState from '@/shared/ui/AsyncState.vue'
import StatusDot, { type Tone } from '@/shared/ui/StatusDot.vue'

import { useOutbox, type OutboundMail } from '../api'

/** The latest mails and how they went. */
const props = defineProps<{ workspaceId: string }>()
const outbox = useOutbox(() => props.workspaceId)

const TONES: Record<OutboundMail['status'], Tone> = { queued: 'off', sending: 'busy', sent: 'ok', failed: 'error' }
const kindOf = (mail: OutboundMail) => (hasText(`notifications.mail.kinds.${mail.kind}`) ? t(`notifications.mail.kinds.${mail.kind}`) : mail.kind)

/** Facts beside each other: what it is, who gets it, when, how often it was tried. */
const factsOf = (mail: OutboundMail) =>
  [
    kindOf(mail),
    mail.to_address,
    dateTimeText(mail.sent_at ?? mail.created_at),
    mail.attempts > 1 ? t('notifications.mail.outbox.attempt', { count: mail.attempts }) : '',
  ]
    .filter(Boolean)
    .join(' · ')
</script>

<template>
  <AsyncState :query="outbox" :what="t('notifications.mail.outbox.title')">
    <p v-if="!outbox.data.value?.length" class="tp-sub">{{ t('notifications.mail.outbox.empty') }}</p>
    <ul v-else data-testid="mail-outbox">
      <li v-for="mail in outbox.data.value" :key="mail.id" data-testid="outbox-row">
        <span class="words">
          <b>{{ mail.subject }}</b>
          <span class="tp-sub">{{ factsOf(mail) }}</span>
          <span v-if="mail.error && mail.status !== 'sent'" class="tp-sub tp-warn">{{ reasonText(mail.error) }}</span>
        </span>
        <span class="tp-sub state"><StatusDot :tone="TONES[mail.status]" /> {{ t(`notifications.mail.status.${mail.status}`) }}</span>
      </li>
    </ul>
  </AsyncState>
</template>

<style scoped>
li {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 58px;
  padding: 8px 0;
  border-bottom: 1px solid var(--tp-border);
}

li:last-child {
  border-bottom: 0;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

.words > * {
  overflow-wrap: anywhere;
}

b {
  font-weight: 550;
}

.state {
  display: flex;
  align-items: center;
  flex: none;
  gap: 7px;
}
</style>
