<script setup lang="ts">
import { computed, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Avatar from '@/shared/ui/Avatar.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useShares, useTeamGroups, useTeamMembers, type SharedThing, type TeamGroup, type TeamMember } from '../api'
import { limitText, shareIcon, shareKey, shareName } from '../texts'
import { useTeamActions } from '../useTeamActions'
import GroupSheet from './GroupSheet.vue'

/** 分组: department groups with shared pools/proxies/toolkit and combined monthly token budgets. */
const groups = useTeamGroups()
const members = useTeamMembers()
const shares = useShares()
const actions = useTeamActions()

const editing = ref<TeamGroup | 'new' | null>(null)

const memberById = computed(() => {
  const map = new Map<string, TeamMember>()
  for (const m of members.data.value ?? []) map.set(m.user_id, m)
  return map
})

/** Group-shareable resources (seats stay per-person under Shared). */
const shareable = computed(() => (shares.data.value ?? []).filter((item) => item.kind !== 'seat'))

const hasShare = (group: TeamGroup, thing: SharedThing) => group.shares.some((s) => shareKey(s) === shareKey(thing))
const percent = (group: TeamGroup) =>
  group.monthly_tokens ? Math.min(100, (group.used_tokens / group.monthly_tokens) * 100) : null
const isFull = (group: TeamGroup) => (percent(group) ?? 0) >= 100
</script>

<template>
  <AsyncState :query="groups" :what="t('team.tab.groups')">
    <EmptyState
      v-if="!groups.data.value?.length"
      icon="team"
      :title="t('team.group.emptyTitle')"
      :description="t('team.group.emptyHint')"
    >
      <UiButton kind="primary" icon="plus" @click="editing = 'new'">{{ t('team.group.add') }}</UiButton>
    </EmptyState>
    <template v-else>
      <div class="bar">
        <UiButton kind="primary" icon="plus" @click="editing = 'new'">{{ t('team.group.add') }}</UiButton>
      </div>
      <div class="cards">
        <section v-for="group in groups.data.value" :key="group.id" class="card" data-testid="team-group-card">
          <header class="card-head">
            <Tile icon="team" />
            <div class="card-title">
              <b class="tp-strong">{{ group.name }}</b>
              <span class="tp-sub">{{ t('team.group.memberCount', { count: group.member_ids.length }) }}</span>
            </div>
            <div class="card-actions">
              <IconButton icon="edit" :label="t('team.group.edit')" @click="editing = group" />
              <IconButton icon="trash" :label="t('team.group.remove')" @click="actions.deleteGroup(group)" />
            </div>
          </header>

          <div class="budget">
            <div class="budget-row">
              <span class="tp-sub">{{ t('team.group.budget') }}</span>
              <span class="tp-number" :class="isFull(group) ? 'tp-warn' : 'tp-sub'">
                {{ formatTokens(group.used_tokens) }}
                {{ group.monthly_tokens === null ? `· ${limitText(null)}` : `/ ${limitText(group.monthly_tokens)}` }}
              </span>
            </div>
            <Meter
              v-if="percent(group) !== null"
              :value="percent(group)"
              :label="t('team.group.budgetLabel', { name: group.name })"
              :color="isFull(group) ? 'var(--tp-warning-fill)' : 'var(--tp-success)'"
              :height="5"
            />
          </div>

          <div class="roster">
            <span v-if="!group.member_ids.length" class="tp-sub">{{ t('team.group.noMembers') }}</span>
            <span v-for="uid in group.member_ids" :key="uid" class="person">
              <Avatar :id="uid" :name="memberById.get(uid)?.display_name ?? ''" small />
              <span class="tp-sub">{{ memberById.get(uid)?.display_name ?? '' }}</span>
            </span>
          </div>

          <div class="shares">
            <p class="shares-title">{{ t('team.group.shares') }}</p>
            <p v-if="!shareable.length" class="tp-sub">{{ t('team.group.noShares') }}</p>
            <SettingRow
              v-for="thing in shareable"
              :key="shareKey(thing)"
              :icon="shareIcon(thing)"
              :title="shareName(thing)"
              dense
            >
              <UiSwitch
                :model-value="hasShare(group, thing)"
                :label="shareName(thing)"
                @update:model-value="(on) => actions.toggleGroupShare(group, thing, on)"
              />
            </SettingRow>
          </div>
        </section>
      </div>
      <p class="tp-sub note">{{ t('team.group.seatNote') }}</p>
    </template>
  </AsyncState>
  <GroupSheet v-model:target="editing" />
</template>

<style scoped>
.bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.cards {
  display: grid;
  gap: 14px;
}

.card {
  display: grid;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
}

.card-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.card-title {
  display: grid;
  flex: 1;
  min-width: 0;
}

.card-actions {
  display: flex;
  gap: 4px;
}

.budget {
  display: grid;
  gap: 6px;
}

.budget-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
}

.roster {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding-top: 4px;
}

.person {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.shares {
  padding-top: 10px;
  border-top: 1px solid var(--tp-border);
}

.shares-title {
  margin: 0 0 4px;
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--tp-text-muted);
}

.note {
  margin-top: 14px;
  line-height: 1.6;
}
</style>
