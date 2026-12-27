<script setup lang="ts">
import { toRef } from 'vue'

import { traceLog } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { dateTimeText, stampText } from '@/shared/lib/time'
import UiButton from '@/shared/ui/UiButton.vue'

import { usePoolEvents, type Pool } from '../api'
import { usePoolActions } from '../usePoolActions'

/** 换号记录: who took over from whom and why. The last one can be taken back. */
const props = defineProps<{ pool: Pool; now: Date; editable: boolean }>()
const events = usePoolEvents(toRef(() => props.pool.id))
const actions = usePoolActions()
</script>

<template>
  <ul v-if="events.data.value?.length">
    <li v-for="(event, i) in events.data.value" :key="event.id">
      <time :datetime="event.at" :title="dateTimeText(event.at)" class="tp-sub tp-number">{{ stampText(event.at, now) }}</time>
      <span class="what">
        {{ event.from_name ? t('pools.switched', { from: event.from_name, to: event.to_name }) : event.to_name }}
        <span class="tp-sub">{{ reasonText(event.reason) }}</span>
        <span v-if="event.reverted" class="tp-sub"> · {{ t('pools.takenBack') }}</span>
      </span>
      <UiButton v-if="traceLog(event.trace_id)" kind="link" @click="traceLog(event.trace_id)?.()">{{ t('common.viewLog') }}</UiButton>
      <UiButton
        v-if="i === 0 && editable && event.from_account_id && !event.reverted && pool.use === 'launch'"
        kind="link"
        @click="actions.revert(pool, event.id, event.from_name)"
      >
        {{ t('pools.switchBack') }}
      </UiButton>
    </li>
  </ul>
  <p v-else class="tp-sub">{{ events.isError.value ? t('pools.historyFailed') : t('pools.noHistory') }}</p>
</template>

<style scoped>
li {
  display: flex;
  align-items: baseline;
  gap: 12px;
  min-height: 28px;
  font-size: 13px;
}

time {
  flex: none;
  min-width: 78px;
}

.what {
  flex: 1;
  min-width: 0;
}
</style>
