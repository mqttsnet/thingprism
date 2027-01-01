<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { BoardItem } from '../../content'
import { countWindows } from '../figures'
import { useBoardView } from '../view'

/** The windows somebody has open, and whether one waits for them. */
defineProps<{ item: BoardItem; /** Each window can be brought up. */ live?: boolean }>()
const emit = defineEmits<{ do: [what: `window:${string}`] }>()
const { view } = useBoardView()

const MOST = 3
const count = computed(() => countWindows(view.value.content))
const rows = computed(() =>
  view.value.content.windows.slice(0, MOST).map((window) => ({
    ...window,
    accountName: view.value.content.accounts.find((a) => a.id === window.account)?.name ?? '',
  })),
)
const note = computed(() => {
  const { open, busy, waiting } = count.value
  if (!open) return t('board.windows.none')
  if (waiting) return t('board.windows.waiting', { count: waiting })
  return t(busy ? 'board.windows.fine' : 'board.windows.idle')
})
</script>

<template>
  <template v-if="item.size === 's'">
    <p class="heading">{{ t('board.kinds.work.name') }}</p>
    <p class="big">{{ count.busy + count.waiting }}<em>{{ t('board.windows.inUse') }}</em></p>
    <p class="note" :class="{ pressing: count.waiting }">{{ note }}</p>
  </template>
  <p v-else-if="!rows.length" class="note alone">{{ note }}</p>
  <div v-else class="list windows">
    <component
      :is="live ? 'button' : 'div'"
      v-for="window in rows"
      :key="window.id"
      :type="live ? 'button' : undefined"
      @click="live && emit('do', `window:${window.id}`)"
    >
      <Icon :name="window.vendor" :size="18" />
      <span class="names"><b class="tp-ellipsis">{{ window.name }}</b><small class="tp-ellipsis">{{ window.accountName }}</small></span>
      <em :class="window.state">{{ t(`board.states.${window.state}`) }}</em>
    </component>
  </div>
</template>
