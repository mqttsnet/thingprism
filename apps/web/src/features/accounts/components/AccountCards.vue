<script setup lang="ts">
import type { Account } from '../api'
import type { StateContext } from '../state'
import AccountButtons from './AccountButtons.vue'
import AccountName from './AccountName.vue'
import AccountStateText from './AccountStateText.vue'
import QuotaBars from './QuotaBars.vue'

/** The same accounts as cards, for a few of them or a narrow window. */
defineProps<{ accounts: readonly Account[]; context: StateContext }>()
const emit = defineEmits<{ open: [id: string] }>()
</script>

<template>
  <ul class="cards">
    <li v-for="account in accounts" :key="account.id" @click="emit('open', account.id)">
      <div class="head">
        <button type="button" class="open" @click.stop="emit('open', account.id)"><AccountName :account="account" plain /></button>
        <span v-if="account.plan" class="plan">{{ account.plan }}</span>
      </div>
      <QuotaBars :account="account" :low-percent="context.lowPercent" :now="context.now" />
      <div class="foot">
        <AccountStateText :account="account" :context="context" class="tp-sub" />
        <AccountButtons :account="account" />
      </div>
    </li>
  </ul>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(248px, 1fr));
  gap: 12px;
  padding: 6px 2px 10px;
}

li {
  display: grid;
  gap: 12px;
  padding: 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-l);
  cursor: pointer;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    border-color 0.16s;
  content-visibility: auto;
  contain-intrinsic-size: auto 150px;
}

li:hover {
  border-color: var(--tp-text-faint);
}

li:active:not(:has(button:active)) {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

.head,
.foot {
  display: flex;
  align-items: center;
  gap: 8px;
}

.open {
  flex: 1;
  min-width: 0;
}

.foot > :first-child {
  flex: 1;
}

.plan {
  flex: none;
  padding: 1px 8px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft-strong);
  font-size: 11.5px;
  font-weight: 600;
}

li :deep(.bars) {
  width: auto;
}
</style>
