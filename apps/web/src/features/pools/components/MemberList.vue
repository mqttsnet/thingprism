<script setup lang="ts">
import { computed, ref } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { t } from '@/shared/i18n/text'
import { useSortable } from '@/shared/motion/useSortable'

import type { Pool } from '../api'
import { orderRows, reorder } from '../order'
import { usePoolActions } from '../usePoolActions'
import MemberRow from './MemberRow.vue'

/** The members in the order they are used, sorted by dragging. Below the line are the backups. */
const props = defineProps<{ pool: Pool; now: Date; editable: boolean }>()
const accounts = useAccounts()
const actions = usePoolActions()

const list = ref<HTMLElement | null>(null)
const rows = computed(() => orderRows(props.pool.members))
const backups = computed(() => rows.value.at(-1)?.kind === 'member')

const sort = useSortable(
  () => list.value,
  (from, to) => void actions.setOrder(props.pool, reorder(rows.value, from, to)),
)
</script>

<template>
  <ol ref="list" class="members" :class="{ sorting: sort.dragging.value !== null }">
    <li
      v-for="(row, i) in rows"
      :key="row.kind === 'line' ? 'line' : row.member.account_id"
      data-sort
      :class="{ held: sort.dragging.value === i }"
      :style="sort.rowStyle(i)"
    >
      <p v-if="row.kind === 'line'" class="tp-sub line">{{ t(backups ? 'pools.backups' : 'pools.dropHere') }}</p>
      <MemberRow
        v-else
        :pool="pool"
        :member="row.member"
        :account="accounts.byId.value.get(row.member.account_id)"
        :now="now"
        :editable="editable"
        @grab="(event) => sort.onPointerDown(event, i)"
        @step="(event) => sort.onKeyDown(event, i)"
      />
    </li>
  </ol>
</template>

<style scoped>
.members {
  position: relative;
}

li {
  position: relative;
}

li + li:not(.held) {
  border-top: 1px solid var(--tp-border);
}

.sorting li:not(.held) {
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

.held {
  z-index: 2;
  border-radius: var(--tp-radius);
  box-shadow: var(--tp-pop-shadow);
}

.line {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 34px;
  background: var(--tp-surface);
}

.line::after {
  flex: 1;
  border-top: 1px dashed var(--tp-border);
  content: '';
}
</style>
