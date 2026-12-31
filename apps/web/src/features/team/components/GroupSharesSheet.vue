<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useShares, useTeamGroups, type SharedThing } from '../api'
import { shareIcon, shareKey, shareName } from '../texts'
import { useTeamActions } from '../useTeamActions'

/** What a group may use; each switch counts at once. Seats are given to a person, not to a group. */
const id = defineModel<string | null>('group', { required: true })
const groups = useTeamGroups()
const shares = useShares()
const actions = useTeamActions()

const open = computed({ get: () => id.value !== null, set: (is) => is || (id.value = null) })
const group = useLast(() => groups.data.value?.find((g) => g.id === id.value))
const things = computed(() => (shares.data.value ?? []).filter((thing) => thing.kind !== 'seat'))
const has = (thing: SharedThing) => !!group.value?.shares.some((s) => shareKey(s) === shareKey(thing))
</script>

<template>
  <Sheet v-model:open="open" :title="t('team.group.sharesOf', { name: group?.name ?? '' })" :description="t('team.group.seatNote')">
    <p v-if="!things.length" class="tp-sub">{{ t('team.group.noShares') }}</p>
    <SettingRow v-for="thing in things" :key="shareKey(thing)" :icon="shareIcon(thing)" :title="shareName(thing)" dense>
      <UiSwitch :model-value="has(thing)" :label="shareName(thing)" @update:model-value="(on) => group && actions.toggleGroupShare(group, thing, on)" />
    </SettingRow>
    <template #footer><UiButton kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton></template>
  </Sheet>
</template>
