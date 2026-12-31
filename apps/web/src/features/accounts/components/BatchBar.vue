<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useTransferFlow } from '@/features/transfer/transferFlow'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'

import type { Account } from '../api'
import { useAccountActions } from '../useAccountActions'
import { useAccountRights } from '../useAccountRights'

/** What to do with all selected accounts; it stands at the foot of the list while there are any. */
const props = defineProps<{ accounts: readonly Account[]; /** How many could be selected. */ total: number }>()
const emit = defineEmits<{ clear: []; all: [] }>()
const actions = useAccountActions()
const transfer = useTransferFlow()
const { allowed } = useWorkspace()
const { mayPool } = useAccountRights()

const hasPaused = computed(() => props.accounts.some((a) => a.status === 'paused'))
const hasActive = computed(() => props.accounts.some((a) => a.status !== 'paused'))
const hasTags = computed(() => props.accounts.some((a) => a.tags.length > 0))
const hasCooling = computed(() => {
  const nowMs = Date.now()
  return props.accounts.some(
    (a) => (a.cooldown_until && new Date(a.cooldown_until).getTime() > nowMs) || (a.resting_models?.length ?? 0) > 0,
  )
})

const buttons = computed(() => [
  ...(mayPool.value ? [{ icon: 'pool', label: 'accounts.action.pool', run: actions.setPool }] : []),
  { icon: 'globe', label: 'accounts.action.proxy', run: actions.setProxy },
  { icon: 'tag', label: 'accounts.addTag', run: actions.addTag },
  ...(hasTags.value ? [{ icon: 'x', label: 'accounts.removeTag', run: actions.removeTag }] : []),
  { icon: 'refresh', label: 'common.refresh', run: actions.refresh },
  ...(hasCooling.value ? [{ icon: 'play', label: 'accounts.action.wake', run: actions.wake }] : []),
  ...(hasPaused.value ? [{ icon: 'play', label: 'accounts.action.resume', run: actions.resume }] : []),
  ...(hasActive.value ? [{ icon: 'pause', label: 'accounts.action.pause', run: actions.pause }] : []),
])

/** The selection has done its work once the action went through. */
async function run(action: (list: readonly Account[]) => Promise<boolean>) {
  if (await action(props.accounts)) emit('clear')
}

function remove() {
  actions.remove(props.accounts)
  emit('clear')
}
</script>

<template>
  <div class="batch tp-selection-toolbar" role="toolbar" :aria-label="t('accounts.selected', { count: accounts.length })">
    <b>{{ t('accounts.selected', { count: accounts.length }) }}</b>
    <button v-if="accounts.length < total" type="button" :title="t('accounts.selectAll')" @click="emit('all')">
      <Icon name="check" :size="16" /><span>{{ t('accounts.selectAll') }}</span>
    </button>
    <button v-for="button in buttons" :key="button.label" type="button" :title="t(button.label)" @click="run(button.run)">
      <Icon :name="button.icon" :size="16" /><span>{{ t(button.label) }}</span>
    </button>
    <button v-if="allowed('accounts.export')" type="button" :title="t('accounts.action.export')" @click="transfer.openExport(accounts.map((a) => a.id), () => emit('clear'))">
      <Icon name="up2" :size="16" /><span>{{ t('accounts.action.export') }}</span>
    </button>
    <button type="button" :title="t('accounts.action.remove')" @click="remove">
      <Icon name="trash" :size="16" /><span>{{ t('accounts.action.remove') }}</span>
    </button>
    <IconButton icon="x" :label="t('accounts.clearSelection')" @click="emit('clear')" />
  </div>
</template>

<style scoped>
.batch {
  display: flex;
  flex: none;
  align-items: center;
  gap: 4px;
  margin-top: 10px;
  padding: 7px 8px 7px 16px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-text);
  color: var(--tp-surface);
  animation: tp-view-in 0.32s var(--tp-spring);
}

b {
  flex: 1;
  font-weight: 600;
  white-space: nowrap;
}

button {
  color: inherit;
}

.batch > button:not(.icon-button) {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 11px;
  border-radius: var(--tp-radius-m);
  font-size: 13px;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

.batch > button:hover {
  background: color-mix(in srgb, var(--tp-surface) 18%, transparent);
  color: inherit;
}

.batch > button:active {
  transform: scale(0.965);
  transition-duration: 0.06s;
}

@media (max-width: 1000px) {
  button span {
    display: none;
  }
}

@media (max-width: 760px) {
  .batch {
    position: sticky;
    bottom: calc(env(safe-area-inset-bottom) + 58px);
    z-index: 5;
  }
}
</style>
