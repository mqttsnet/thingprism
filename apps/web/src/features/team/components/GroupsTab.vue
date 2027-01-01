<script setup lang="ts">
import { computed, ref } from 'vue'

import { listText, t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Avatar from '@/shared/ui/Avatar.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'
import { RowOf } from '@/shared/ui/row'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useShares, useTeamGroups, useTeamMembers, type TeamGroup } from '../api'
import { limitText, shareKey, shareName } from '../texts'
import { useTeamActions } from '../useTeamActions'
import GroupSharesSheet from './GroupSharesSheet.vue'
import GroupSheet from './GroupSheet.vue'

/** 分组: who belongs together, what they may use together, and how much of it. */
const editing = defineModel<TeamGroup | 'new' | null>('editing', { required: true })
const groups = useTeamGroups()
const members = useTeamMembers()
const shares = useShares()
const actions = useTeamActions()
/** The group whose shares are open. */
const sharing = ref<string | null>(null)

const nameById = computed(() => new Map((members.data.value ?? []).map((m) => [m.user_id, m.display_name])))
const sharedWith = (group: TeamGroup) =>
  (shares.data.value ?? []).filter((thing) => thing.kind !== 'seat' && group.shares.some((s) => shareKey(s) === shareKey(thing))).map(shareName)
const percent = (group: TeamGroup) => (group.monthly_tokens ? Math.min(100, (group.used_tokens / group.monthly_tokens) * 100) : null)
/** From here on whoever manages the team has been told. */
const NEAR = 80
const isFull = (group: TeamGroup) => (percent(group) ?? 0) >= 100
const isNear = (group: TeamGroup) => (percent(group) ?? 0) >= NEAR
</script>

<template>
  <AsyncState :query="groups" :what="t('team.tab.groups')">
    <EmptyState v-if="!groups.data.value?.length" icon="team" :title="t('team.group.emptyTitle')" :description="t('team.group.emptyHint')" />
    <ul v-else>
      <li v-for="group in groups.data.value" :key="group.id" data-testid="team-group-card">
        <Tile icon="team" />
        <span class="words">
          <b class="tp-strong tp-ellipsis">{{ group.name }}</b>
          <span class="tp-sub tp-ellipsis" :title="listText(sharedWith(group))">{{ listText(sharedWith(group)) || t('team.group.nothingShared') }}</span>
        </span>
        <span class="people" role="img" :aria-label="t('team.group.memberCount', { count: group.member_ids.length })">
          <Avatar v-for="id in group.member_ids" :id="id" :key="id" :name="nameById.get(id) ?? ''" small :title="nameById.get(id)" />
        </span>
        <span class="budget">
          <span class="tp-number" :class="isNear(group) ? 'tp-warn' : 'tp-sub'">
            {{ group.monthly_tokens === null ? t('team.group.used', { used: formatTokens(group.used_tokens) }) : `${formatTokens(group.used_tokens)} / ${limitText(group.monthly_tokens)}` }}
          </span>
          <Meter
            v-if="percent(group) !== null"
            :value="percent(group)"
            :label="t('team.group.budgetLabel', { name: group.name })"
            :color="isNear(group) ? 'var(--tp-warning-fill)' : 'var(--tp-success-fill)'"
            :height="4"
          />
          <span v-if="isNear(group)" class="tp-sub">{{ isFull(group) ? t('team.group.budgetUsedUp') : t('team.group.budgetNear', { percent: Math.floor(percent(group)!) }) }}</span>
        </span>
        <span class="buttons">
          <RowOf :name="group.name">
            <UiButton size="s" @click="sharing = group.id">{{ t('team.tab.shares') }}</UiButton>
            <IconButton icon="edit" :label="t('team.group.edit')" @click="editing = group" />
            <IconButton icon="trash" :label="t('team.group.remove')" @click="actions.deleteGroup(group)" />
          </RowOf>
        </span>
      </li>
    </ul>
  </AsyncState>
  <GroupSheet v-model:target="editing" />
  <GroupSharesSheet v-model:group="sharing" />
</template>

<style scoped>
li {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 64px;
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

.people {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.budget {
  display: grid;
  gap: 5px;
  width: 120px;
}

.buttons {
  display: flex;
  align-items: center;
  gap: 2px;
}

@media (max-width: 760px) {
  li {
    flex-wrap: wrap;
  }

  .words {
    flex-basis: calc(100% - 60px);
  }

  .people {
    flex: 1;
  }
}
</style>
