<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'

import { useAccountApi, useAccountSettings } from '../api'

/** 设置 → 通用: how often the quota of an account in use is read. */
const CHOICES = [5, 15, 30, 60]
const { isAdmin } = useWorkspace()
const settings = useAccountSettings()
const api = useAccountApi()

const minutes = computed({
  get: () => settings.data.value?.quota_refresh_minutes ?? null,
  set: (next) => {
    const current = settings.data.value
    if (current && next) void attempt(api.saveSettings({ ...current, quota_refresh_minutes: next }), t('common.failed'))
  },
})
</script>

<template>
  <SettingRow v-if="minutes !== null" icon="refresh" :title="t('accounts.refreshEvery')" :description="t('accounts.refreshEveryHint')">
    <Segmented
      v-if="isAdmin"
      v-model="minutes"
      :label="t('accounts.refreshEvery')"
      :options="CHOICES.map((count) => ({ value: count, label: t('time.minutes', { count }) }))"
    />
    <span v-else class="tp-sub">{{ t('time.minutes', { count: minutes }) }}</span>
  </SettingRow>
</template>
