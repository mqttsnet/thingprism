<script setup lang="ts">
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTeamApi, type TeamSettings } from '../api'
import { limitText } from '../texts'
import { useTeamActions } from '../useTeamActions'
import WhoSeesWhat from './WhoSeesWhat.vue'

/** What applies to every member, and what the team can and cannot see. */
const AT_LIMIT: readonly TeamSettings['at_limit'][] = ['stop', 'tell']
const api = useTeamApi()
const { settings, changeTeamLimit } = useTeamActions()

const change = (part: Partial<TeamSettings>) =>
  settings.data.value && attempt(api.saveSettings({ ...settings.data.value, ...part }), t('common.failed'))
</script>

<template>
  <AsyncState :query="settings" :what="t('team.tab.settings')">
    <div v-if="settings.data.value" class="page">
      <SettingRow icon="chart" :title="t('team.settings.limit')" :description="t('team.settings.limitHint')">
        <UiButton @click="changeTeamLimit">{{ limitText(settings.data.value.member_tokens ?? null) }}</UiButton>
      </SettingRow>
      <SettingRow icon="pause" :title="t('team.settings.atLimit')" :description="t(`team.settings.atLimitHint.${settings.data.value.at_limit}`)">
        <Segmented
          :model-value="settings.data.value.at_limit"
          :label="t('team.settings.atLimit')"
          :options="AT_LIMIT.map((value) => ({ value, label: t(`team.settings.atLimits.${value}`) }))"
          @update:model-value="(at_limit) => at_limit && change({ at_limit })"
        />
      </SettingRow>
      <WhoSeesWhat />
    </div>
  </AsyncState>
</template>

<style scoped>
.page {
  max-width: 680px;
}
</style>
