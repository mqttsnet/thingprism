<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { attempt, traceLog } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { dayText } from '@/shared/lib/time'
import Halo from '@/shared/ui/Halo.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useMove, useTransferApi, type Move } from '../api'
import { useSaveMove } from '../saveMove'
import { stepOf, wordsOf, type MoveWords } from '../state'
import { useTransferFlow } from '../transferFlow'

/** Sign-ins on their way to another computer: from being set aside until it works over there. */
const flow = useTransferFlow()
const api = useTransferApi()
const saveMove = useSaveMove()
const { providerIcon } = useVendors()

const { data: move } = useMove(computed(() => flow.moving))
const open = computed({ get: () => flow.moving !== null, set: (is) => is || flow.closeMove() })
const busy = ref(false)

const step = computed(() => stepOf(move.value))
const SIGNS: Record<MoveWords, { icon: string; state?: 'running' | 'good' | 'bad' }> = {
  packing: { icon: 'box', state: 'running' },
  ready: { icon: 'lock', state: 'good' },
  away: { icon: 'laptop' },
  works: { icon: 'check', state: 'good' },
  tooOld: { icon: 'clock' },
  failed: { icon: 'warn', state: 'bad' },
  arrived: { icon: 'check', state: 'good' },
  returned: { icon: 'check', state: 'good' },
  returning: { icon: 'refresh', state: 'running' },
  returnsLater: { icon: 'clock' },
  deleting: { icon: 'refresh', state: 'running' },
  deletesLater: { icon: 'clock' },
}
const over = computed(() => step.value === 'arrived' || step.value === 'returned' || step.value === 'failed')

/** What to say about one of them, while it matters. */
function lineOf(item: Move['items'][number]): string {
  if (item.state === 'failed') return t('transfer.move.stays', { reason: reasonText(item.reason) || t('common.failed') })
  if (item.taken) return t('transfer.move.taken')
  return step.value === 'packing' || step.value === 'ready' ? t(`transfer.move.${item.state}`) : ''
}

/** A computer that is on answers within a second or two. */
const ANSWERS_WITHIN = 6_000
const late = ref(false)
watch(
  () => move.value?.waiting ?? false,
  (waits, _before, onCleanup) => {
    late.value = false
    if (!waits) return
    const timer = setTimeout(() => (late.value = true), ANSWERS_WITHIN)
    onCleanup(() => clearTimeout(timer))
  },
  { immediate: true },
)
const words = computed(() => wordsOf(step.value, move.value?.waiting ?? false, late.value))

async function act(work: (id: string) => Promise<unknown>) {
  if (!move.value) return
  busy.value = true
  await work(move.value.id)
  busy.value = false
}
const save = () => act(saveMove)
const finish = () => act((id) => attempt(api.finishMove(id), t('common.failed')))
const back = () => act((id) => attempt(api.takeMoveBack(id), t('common.failed')))
</script>

<template>
  <Sheet v-model:open="open" :label="t(`transfer.move.${words}`)" :locked="step === 'packing'">
    <Halo
      v-bind="SIGNS[words]"
      :title="t(`transfer.move.${words}`)"
      :description="t(`transfer.move.${words}Hint`, { date: move ? dayText(move.use_until) : '' })"
    >
      <UiButton v-if="step === 'failed' && traceLog(move?.trace_id)" kind="link" @click="traceLog(move?.trace_id)?.()">
        {{ t('common.viewLog') }}
      </UiButton>
    </Halo>
    <ul v-if="move && (!over || step === 'failed')">
      <li v-for="item in move.items" :key="item.account_id ?? item.name">
        <Tile :icon="providerIcon(item.provider)" size="s" />
        <span class="words">
          <b class="tp-ellipsis">{{ item.name }}</b>
          <span v-if="lineOf(item)" class="tp-sub" :class="{ 'tp-warn': item.state === 'failed' }">{{ lineOf(item) }}</span>
        </span>
      </li>
    </ul>

    <template #footer>
      <UiButton v-if="over" kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
      <div v-else class="answers">
        <UiButton v-if="step === 'ready'" kind="primary" wide icon="down2" :loading="busy" @click="save">{{ t('transfer.move.save') }}</UiButton>
        <template v-else-if="step !== 'packing'">
          <UiButton kind="primary" wide icon="check" :loading="busy" @click="finish">{{ t('transfer.move.arrivedThere') }}</UiButton>
          <p v-if="step !== 'works'" class="tp-sub">{{ t('transfer.move.arrivedThereHint') }}</p>
        </template>
        <UiButton v-if="step === 'away'" wide icon="down2" :disabled="busy" @click="save">{{ t('transfer.move.again') }}</UiButton>
        <UiButton v-if="move?.may_come_back" wide :disabled="busy" @click="back">
          {{ t(step === 'tooOld' ? 'transfer.move.back' : 'transfer.move.cancel') }}
        </UiButton>
      </div>
    </template>
  </Sheet>
</template>

<style scoped>
ul {
  margin-top: 16px;
}

li {
  display: flex;
  align-items: center;
  gap: 11px;
  min-height: 46px;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}

.answers {
  display: grid;
  gap: 8px;
}

.answers p {
  text-align: center;
}
</style>
