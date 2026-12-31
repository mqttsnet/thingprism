<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { useEmailText } from '@/app/emailText'
import { useWorkspace } from '@/app/useWorkspace'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import { RowOf } from '@/shared/ui/row'

import { revokeInvitation, useInvitations } from '../api'

/** Invitations nobody has used yet. */
const { workspaceId } = useWorkspace()
const client = useQueryClient()
const emailText = useEmailText()
const invitations = useInvitations(workspaceId)
const pending = computed(() => (invitations.data.value ?? []).filter((i) => i.status === 'pending'))

async function revoke(id: string) {
  if (await attempt(revokeInvitation(workspaceId.value, id), t('common.failed'))) toastDone(t('team.revoked'))
  await client.invalidateQueries({ queryKey: ['invitations', workspaceId.value] })
}
</script>

<template>
  <section v-if="pending.length" class="invitations">
    <h2 class="tp-heading">{{ t('team.invitations') }}</h2>
    <ul>
      <li v-for="invitation in pending" :key="invitation.id" data-testid="invitation-row">
        <b class="tp-strong">{{ emailText(invitation.email) || t('team.anyone') }}</b>
        <span class="tp-sub">{{ t(`roles.${invitation.role}`) }}</span>
        <span
          v-if="invitation.email_delivery"
          class="tp-sub"
          :class="{ 'tp-warn': invitation.email_delivery.status === 'failed' }"
          :title="reasonText(invitation.email_delivery.error) || undefined"
          data-testid="invitation-mail"
        >
          {{ t(`team.mail.${invitation.email_delivery.status}`) }}
        </span>
        <span class="tp-sub until">{{ t('team.validUntil', { time: dateTimeText(invitation.expires_at) }) }}</span>
        <RowOf :name="invitation.email || t('team.anyone')"><UiButton kind="link" @click="revoke(invitation.id)">{{ t('team.revoke') }}</UiButton></RowOf>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.invitations {
  margin-top: 24px;
}

li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  min-height: 44px;
  border-bottom: 1px solid var(--tp-border);
}

li:last-child {
  border-bottom: 0;
}

.until {
  margin-left: auto;
}
</style>
