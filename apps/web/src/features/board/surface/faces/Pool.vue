<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'

import type { BoardItem } from '../../content'
import Bar from '../Bar.vue'
import { backText, levelOf, poolOf } from '../figures'
import { useBoardView } from '../view'

/** What a pool has left, member by member, and who is next. */
const props = defineProps<{ item: BoardItem }>()
const { view, colour } = useBoardView()

const MOST = 6
const pool = computed(() => poolOf(view.value.content, props.item.of))
const accountOfId = (id: string | null) => view.value.content.accounts.find((a) => a.id === id)
const parts = computed(() =>
  (pool.value?.members ?? []).slice(0, MOST).map(({ id, left }) => {
    const account = accountOfId(id)
    return { id, left, color: account ? colour(account, levelOf(left, view.value.content.low)) : 'var(--tp-board-muted)' }
  }),
)
const note = computed(() => {
  if (!pool.value) return t('board.pool.none')
  const next = accountOfId(pool.value.next)
  if (next) return t('board.pool.next', { name: next.name })
  return pool.value.next ? '' : backText(pool.value.back_at, view.value.now) || t('board.pool.empty')
})
</script>

<template>
  <p class="heading"><span class="tp-ellipsis">{{ pool?.name ?? t('board.kinds.pool.name') }}</span></p>
  <template v-if="pool">
    <p class="big">{{ pool.left === null ? '—' : Math.round(pool.left) }}<em v-if="pool.left !== null">%</em></p>
    <div class="parts" :style="{ '--parts': parts.length }"><Bar v-for="part in parts" :key="part.id" :left="part.left" :color="part.color" /></div>
  </template>
  <p class="note tp-ellipsis" :class="{ pressing: pool && !pool.next }">{{ note }}</p>
</template>
