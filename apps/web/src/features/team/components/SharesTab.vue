<script setup lang="ts">
import { ref } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Avatar from '@/shared/ui/Avatar.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useShares, useTeamMembers, type SharedThing } from '../api'
import { shareHint, shareIcon, shareKey, shareName } from '../texts'
import { useTeamActions } from '../useTeamActions'
import SeatSheet from './SeatSheet.vue'

/** 共享: everything the team can hand out, and with a press on a face who has it. */
const shares = useShares()
const members = useTeamMembers()
const actions = useTeamActions()
const { providerIcon } = useVendors()

const editing = ref<SharedThing | 'new' | null>(null)
const has = (thing: SharedThing, userId: string) => thing.user_ids.includes(userId)
const isFull = (thing: SharedThing) => thing.kind === 'seat' && thing.user_ids.length >= (thing.places ?? 0)
</script>

<template>
  <AsyncState :query="shares" :what="t('team.tab.shares')">
    <EmptyState v-if="!shares.data.value?.length" icon="pool" :title="t('team.share.emptyTitle')" :description="t('team.share.emptyHint')" />
    <ul v-else>
      <li v-for="thing in shares.data.value" :key="shareKey(thing)" class="thing" :data-testid="`share-${thing.kind}`">
        <Tile :icon="(thing.kind === 'seat' && providerIcon(thing.provider)) || shareIcon(thing)" />
        <span class="words">
          <b>{{ shareName(thing) }}</b>
          <span class="tp-sub">{{ shareHint(thing) }}</span>
        </span>
        <template v-if="thing.kind === 'seat'">
          <RowOf :name="shareName(thing)">
            <IconButton icon="edit" :label="t('team.seat.change')" @click="editing = thing" />
            <IconButton icon="trash" :label="t('team.seat.remove')" @click="actions.removeSeats(thing)" />
          </RowOf>
        </template>
        <span class="people" role="group" :aria-label="t('team.share.whoMay', { name: shareName(thing) })">
          <button
            v-for="member in members.data.value"
            :key="member.user_id"
            type="button"
            :aria-pressed="has(thing, member.user_id)"
            :aria-label="member.display_name"
            :title="t(has(thing, member.user_id) ? 'team.share.may' : 'team.share.mayNot', { name: member.display_name })"
            :disabled="!has(thing, member.user_id) && isFull(thing)"
            @click="actions.share(thing, member, !has(thing, member.user_id))"
          >
            <Avatar :id="member.user_id" :name="member.display_name" small />
          </button>
        </span>
      </li>
    </ul>
    <UiButton kind="link" icon="plus" class="add" @click="editing = 'new'">{{ t('team.seat.add') }}</UiButton>
    <p class="tp-sub note">{{ t('team.share.personal') }}</p>
  </AsyncState>
  <SeatSheet v-model:target="editing" />
</template>

<style scoped>
.thing {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--tp-border);
}

.words {
  display: grid;
  flex: 1;
  min-width: 200px;
}

b {
  font-weight: 600;
}

.people {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  /* The ring around a face is outside of it. */
  padding: 2px 3px;
}

.people button {
  border-radius: 50%;
  opacity: 0.32;
  filter: grayscale(1);
  transition:
    opacity 0.16s,
    filter 0.16s,
    transform var(--tp-spring-time) var(--tp-spring);
}

.people button:hover:not(:disabled) {
  opacity: 0.7;
}

.people button:active:not(:disabled) {
  transform: scale(0.92);
  transition-duration: 0.06s;
}

.people button[aria-pressed='true'] {
  box-shadow: 0 0 0 2px var(--tp-secondary);
  opacity: 1;
  filter: none;
}

.add {
  margin-top: 14px;
}

.note {
  max-width: 560px;
  margin-top: 12px;
  line-height: 1.6;
}
</style>
