<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { dateTimeText, elapsedText, stampText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useLogs, type Area, type LogFilter } from '../api'
import { eventText, groupActions, LEVEL_TONES } from '../traces'
import { useLogActions } from '../useLogActions'
import TraceDrawer from './TraceDrawer.vue'

/** Recent traces for one entity (account, proxy, device, pool…), embeddable in any detail drawer. */
const props = withDefaults(
  defineProps<{
    refId: string
    area?: Area
    now?: Date
    limit?: number
  }>(),
  { area: undefined, now: undefined, limit: 6 },
)

const { allowed, workspaceId } = useWorkspace()
const router = useRouter()
const localNow = useNow()
const clock = computed(() => props.now ?? localNow.value)
const canRead = computed(() => allowed('logs.read') && !!props.refId)

const live = ref(false)
const filter = computed<LogFilter>(() => ({ ref: props.refId, limit: 30 }))
const logs = useLogs(filter, live, canRead)
const { fixOf } = useLogActions()

const rows = computed(() =>
  groupActions(logs.data.value?.items ?? [])
    .slice(0, props.limit)
    .map((row) => ({ ...row, fix: fixOf(row.event) })),
)
const activeTrace = ref<string | null>(null)

function why({ event }: (typeof rows.value)[number]): string {
  const reason = reasonText(event.reason)
  if (reason) return reason === eventText(event) ? '' : reason
  return t(event.state === 'started' ? 'logs.running' : 'logs.done')
}

function viewAll() {
  if (!router.hasRoute('settings-logs')) return
  void router.push({
    name: 'settings-logs',
    params: { workspaceId: workspaceId.value },
    query: { ref: props.refId, ...(props.area ? { area: props.area } : {}) },
  })
}
</script>

<template>
  <DrawerSection v-if="canRead" :title="t('logs.recent')">
    <template #action>
      <UiButton v-if="router.hasRoute('settings-logs')" kind="link" size="s" @click="viewAll">
        {{ t('logs.viewAll') }}
      </UiButton>
    </template>
    <p v-if="!logs.isPending.value && !rows.length" class="tp-sub">{{ t('logs.none') }}</p>
    <ul v-else-if="rows.length" class="mini-list">
      <li
        v-for="row in rows"
        :key="row.event.id"
        class="mini-row"
        data-testid="trace-mini-row"
        @click="activeTrace = row.traceId || null"
      >
        <StatusDot :tone="row.event.state === 'started' ? 'busy' : LEVEL_TONES[row.level]" />
        <span class="body">
          <span class="title">
            <b class="tp-strong tp-ellipsis">{{ eventText(row.event) }}</b>
            <span v-if="row.count > 1" class="tp-tag">{{ t('logs.times', { count: row.count }) }}</span>
          </span>
          <span v-if="why(row)" class="tp-sub tp-ellipsis">{{ why(row) }}</span>
        </span>
        <span class="meta tp-sub tp-number cell-nowrap" :title="dateTimeText(row.event.at)">
          <template v-if="row.event.duration_ms">{{ elapsedText(row.event.duration_ms) }} · </template>{{ stampText(row.event.at, clock) }}
        </span>
        <div v-if="row.fix && row.level !== 'info'" class="act" @click.stop>
          <UiButton size="s" @click="row.fix.run">{{ row.fix.label }}</UiButton>
        </div>
      </li>
    </ul>
    <TraceDrawer v-model:trace-id="activeTrace" />
  </DrawerSection>
</template>

<style scoped>
.mini-list {
  display: grid;
  gap: 2px;
  margin-top: 6px;
}

.mini-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 6px 8px;
  border-radius: var(--tp-radius);
  cursor: pointer;
}

.mini-row:hover {
  background: var(--tp-soft);
}

.body {
  display: grid;
  flex: 1;
  min-width: 0;
}

.title {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.meta {
  flex: none;
  font-size: 12px;
}

.act {
  flex: none;
}
</style>
