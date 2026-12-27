<script setup lang="ts">
import { computed, reactive, watchEffect } from 'vue'

import { t } from '@/shared/i18n/text'
import RangeField from '@/shared/ui/RangeField.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { Pool } from '../api'
import { usePoolActions } from '../usePoolActions'

/** 换号规则: when to leave an account and what happens then. */
const props = defineProps<{ pool: Pool; editable: boolean }>()
const actions = usePoolActions()
const gateway = computed(() => props.pool.use === 'gateway')

/** Where the sliders are while they move; the server hears of it when they are let go. */
const limits = reactive({ five: 0, week: 0 })
watchEffect(() => Object.assign(limits, { five: props.pool.limit_five_hour, week: props.pool.limit_week }))
const HIGHEST = 50

const ON_LOW = ['auto', 'ask', 'tell'] as const
const WHEN_EMPTY = ['wait', 'stop'] as const
const onLow = computed({ get: () => props.pool.on_low, set: (on_low) => on_low && void actions.change(props.pool, { on_low }) })
const whenEmpty = computed({ get: () => props.pool.when_empty, set: (when_empty) => when_empty && void actions.change(props.pool, { when_empty }) })
</script>

<template>
  <SettingRow :title="t(gateway ? 'pools.rules.credit' : 'pools.rules.five', { percent: limits.five })" dense>
    <RangeField
      v-model="limits.five"
      :max="HIGHEST"
      :label="t(gateway ? 'pools.rules.credit' : 'pools.rules.five', { percent: limits.five })"
      :disabled="!editable"
      @commit="(limit_five_hour) => actions.change(pool, { limit_five_hour })"
    />
  </SettingRow>
  <template v-if="!gateway">
    <SettingRow :title="t('pools.rules.week', { percent: limits.week })" dense>
      <RangeField
        v-model="limits.week"
        :max="HIGHEST"
        :label="t('pools.rules.week', { percent: limits.week })"
        :disabled="!editable"
        @commit="(limit_week) => actions.change(pool, { limit_week })"
      />
    </SettingRow>
    <SettingRow :title="t('pools.rules.onLow')" dense>
      <Segmented
        v-model="onLow"
        :label="t('pools.rules.onLow')"
        :options="ON_LOW.map((value) => ({ value, label: t(`pools.onLow.${value}`), disabled: !editable }))"
      />
    </SettingRow>
    <SettingRow :title="t('pools.rules.whenEmpty')" dense>
      <Segmented
        v-model="whenEmpty"
        :label="t('pools.rules.whenEmpty')"
        :options="WHEN_EMPTY.map((value) => ({ value, label: t(`pools.whenEmpty.${value}`), disabled: !editable }))"
      />
    </SettingRow>
  </template>
  <SettingRow :title="t('pools.rules.sticky')" :description="t('pools.rules.stickyHint')" dense>
    <UiSwitch
      :model-value="pool.sticky"
      :label="t('pools.rules.sticky')"
      :disabled="!editable"
      @update:model-value="(sticky) => actions.change(pool, { sticky })"
    />
  </SettingRow>
</template>
