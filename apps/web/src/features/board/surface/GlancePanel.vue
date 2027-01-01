<script setup lang="ts">
import { computed } from 'vue'

import type { BoardDeed } from '@/shared/native/board'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Icon from '@/shared/ui/Icon.vue'

import { AUTO } from '../content'
import Bar from './Bar.vue'
import { accountOf, backText, countWindows, levelOf, standingOf } from './figures'
import { useBoardView } from './view'

/** What is asked most often, right under the icon: what the accounts in use have left, and whether one waits. */
defineProps<{ /** Clicked: it stays, with two things to do. */ pinned: boolean; boardOn: boolean; /** There is one here that can be turned on. */ hasBoard?: boolean }>()
const emit = defineEmits<{ do: [what: BoardDeed] }>()
const { view, colour } = useBoardView()

const MOST = 3
const accounts = computed(() => {
  const { content, now } = view.value
  const used = content.in_use.flatMap((id) => content.accounts.find((a) => a.id === id) ?? []).slice(0, MOST)
  return (used.length ? used : [accountOf(content, AUTO)].flatMap((a) => a ?? [])).map((account) => {
    const standing = standingOf(account, content.low, now)
    return {
      account,
      standing,
      /** Something the lines do not say. */
      aside: !['ok', 'low', 'out'].includes(account.state) ? standing.note : '',
      lines: account.quotas.slice(0, 2).map((quota) => ({
        ...quota,
        color: colour(account, levelOf(quota.left, content.low)),
        percent: `${Math.round(quota.left)}%`,
        back: backText(quota.resets_at, now),
      })),
    }
  })
})
const count = computed(() => countWindows(view.value.content))
const tokens = computed(() => (view.value.content.tokens ? formatTokens(view.value.content.tokens.today) : '—'))
</script>

<template>
  <div class="glance glass" role="region" aria-label="ThingPrism">
    <p v-if="!accounts.length" class="note">{{ t('board.noAccounts') }}</p>
    <section v-for="{ account, standing, aside, lines } in accounts" :key="account.id">
      <p class="who">
        <Icon :name="account.vendor" :size="16" /><b class="tp-ellipsis">{{ account.name }}</b>
        <small v-if="aside" class="pressing">{{ aside }}</small>
        <small v-else class="tp-ellipsis">{{ account.use ?? account.vendor_name }}</small>
      </p>
      <div v-if="lines.length" class="pair">
        <div v-for="line in lines" :key="line.label" class="line">
          <p><span>{{ line.label }}</span><b>{{ line.percent }}</b></p>
          <Bar :left="line.left" :color="line.color" />
          <small>{{ line.back }}</small>
        </div>
      </div>
      <p v-else-if="!aside" class="line single"><span>{{ standing.note }}</span><b>{{ standing.value }}{{ standing.unit }}</b></p>
    </section>
    <dl>
      <div><dt>{{ t('board.tokensToday') }}</dt><dd>{{ tokens }}</dd></div>
      <div><dt>{{ t('board.glance.working') }}</dt><dd>{{ count.busy }}</dd></div>
      <div :class="{ pressing: count.waiting }"><dt>{{ t('board.glance.waiting') }}</dt><dd>{{ count.waiting }}</dd></div>
    </dl>
    <div v-if="pinned" class="deeds">
      <button type="button" @click="emit('do', 'open')">{{ t('board.glance.open') }}</button>
      <button v-if="hasBoard" type="button" @click="emit('do', boardOn ? 'off' : 'on')">{{ t(boardOn ? 'board.glance.boardOff' : 'board.glance.boardOn') }}</button>
    </div>
  </div>
</template>

<style scoped>
.glance {
  position: relative;
  width: 320px;
  padding: 14px 16px;
  border-radius: 20px;
}

section + section {
  margin-top: 14px;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.single {
  display: flex;
  font-size: 12px;
}

.single span {
  flex: 1;
}

dl {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--tp-board-track);
}

/* Read as "tokens today: 18.4M", seen with the number on top. */
dl div {
  display: flex;
  flex-direction: column-reverse;
  justify-content: flex-end;
}

dd {
  font-family: var(--tp-round);
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.01em;
  line-height: 1.25;
}

dt {
  color: var(--tp-board-muted);
  font-size: 12px;
}

dl .pressing dt {
  color: inherit;
}

.deeds {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: 1fr;
  gap: 8px;
  margin-top: 12px;
}

.deeds button {
  height: 32px;
  border-radius: 10px;
  background: var(--tp-board-track);
  font-weight: 500;
  text-align: center;
}

.deeds button:active {
  transform: scale(0.96);
}
</style>
