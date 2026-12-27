<script setup lang="ts">
import { usePreferences } from '@/app/preferences'
import { useSession } from '@/app/auth/session'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { maskEmail } from '@/shared/lib/email'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Avatar from '@/shared/ui/Avatar.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'

import { useTeamMembers, type TeamMember } from '../api'
import { limitText } from '../texts'

/** 成员: who is in the team, what they used of what is shared, and whether their seat is signed in. */
defineProps<{ current: string | null }>()
const emit = defineEmits<{ open: [userId: string] }>()

const session = useSession()
const preferences = usePreferences()
const members = useTeamMembers()
const { providerName } = useVendors()
const now = useNow()

const used = (member: TeamMember) => (member.limit ? Math.min(100, (member.tokens / member.limit) * 100) : null)
const isFull = (member: TeamMember) => (used(member) ?? 0) >= 100
const seatText = (member: TeamMember) =>
  member.seats
    .map((seat) => {
      const name = providerName(seat.provider)
      if (!seat.signed_in) return t('team.seat.notSignedIn', { name })
      return seat.remaining === null ? name : t('team.seat.left', { name, percent: seat.remaining })
    })
    .join(' · ')
</script>

<template>
  <AsyncState :query="members" :what="t('team.members')">
    <table class="tp-table">
      <thead>
        <tr>
          <th>{{ t('team.column.member') }}</th>
          <th>{{ t('team.column.role') }}</th>
          <th>{{ t('team.column.month') }}</th>
          <th class="col-mid">{{ t('team.column.seat') }}</th>
          <th class="col-low">{{ t('team.column.last') }}</th>
          <th><span class="tp-visually-hidden">{{ t('common.more') }}</span></th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="member in members.data.value"
          :key="member.user_id"
          class="is-link"
          :class="{ 'is-current': member.user_id === current }"
          data-testid="member-row"
          :data-email="member.email"
          @click="emit('open', member.user_id)"
        >
          <td>
            <span class="who">
              <Avatar :id="member.user_id" :name="member.display_name" />
              <span class="words">
                <b class="tp-strong tp-ellipsis">
                  {{ member.display_name }}<span v-if="member.user_id === session.user?.id" class="tp-sub"> · {{ t('team.you') }}</span>
                </b>
                <span class="tp-sub tp-ellipsis">{{ preferences.hideEmails ? maskEmail(member.email) : member.email }}</span>
              </span>
            </span>
          </td>
          <td class="cell-nowrap">{{ t(`roles.${member.role}`) }}</td>
          <td>
            <span class="month">
              <Meter
                v-if="used(member) !== null"
                :value="used(member)"
                :label="t('team.usedOf', { name: member.display_name })"
                :color="isFull(member) ? 'var(--tp-warning-fill)' : 'var(--tp-success)'"
                :height="5"
              />
              <span class="tp-number cell-nowrap" :class="isFull(member) ? 'tp-warn' : 'tp-sub'">
                {{ formatTokens(member.tokens) }} {{ member.limit === null ? `· ${limitText(null)}` : `/ ${limitText(member.limit)}` }}
              </span>
            </span>
          </td>
          <td class="col-mid tp-sub">{{ seatText(member) || '—' }}</td>
          <td class="col-low tp-sub cell-nowrap">{{ member.last_at ? sinceText(member.last_at, now) : '—' }}</td>
          <td class="cell-actions">
            <div><IconButton icon="next" :label="t('team.detailsOf', { name: member.display_name })" @click.stop="emit('open', member.user_id)" /></div>
          </td>
        </tr>
      </tbody>
    </table>
  </AsyncState>
</template>

<style scoped>
.who {
  display: flex;
  align-items: center;
  gap: 12px;
}

.words {
  display: grid;
  min-width: 0;
}

.month {
  display: grid;
  gap: 4px;
  max-width: 180px;
}
</style>
