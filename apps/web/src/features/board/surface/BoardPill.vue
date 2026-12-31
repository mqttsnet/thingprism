<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { BoardItem } from '../content'
import { accountOf, backText, comparable, countdown, countWindows, levelOf, nextReset, poolOf, proxyOf, standingOf, tokenParts } from './figures'
import { KINDS } from './kinds'
import { useBoardView } from './view'

/** The board folded up: of each card its sign and its one number. */
const Flag = defineAsyncComponent(() => import('@/shared/ui/Flag.vue'))
const props = defineProps<{ items: readonly BoardItem[] }>()
const { view } = useBoardView()

const MOST = 5
interface Chip {
  id: string
  icon?: string
  flag?: string | null
  text: string
  /** Said in words for whoever does not see the icon. */
  label: string
  pressing?: boolean
}

function chipOf(item: BoardItem): Chip | null {
  const { content, now } = view.value
  const chip = { id: item.id, icon: KINDS[item.kind].icon, label: t(`board.kinds.${item.kind}.name`) }
  switch (item.kind) {
    case 'quota': {
      const account = accountOf(content, item.of)
      if (!account) return null
      const { value, unit, pressing } = standingOf(account, content.low, now)
      return { ...chip, icon: account.vendor, label: account.name, text: value + unit, pressing }
    }
    case 'many':
      return { ...chip, text: String(comparable(content).filter((a) => a.state === 'ok' || a.state === 'low').length) }
    case 'tokens': {
      const today = content.tokens && tokenParts(content.tokens.today)
      return today && { ...chip, text: today.value + today.unit }
    }
    case 'work': {
      const { busy, waiting } = countWindows(content)
      return { ...chip, text: String(busy + waiting), pressing: waiting > 0 }
    }
    case 'reset': {
      const next = nextReset(content, now)
      if (!next) return null
      const { value, unit } = countdown(next.at, now)
      return { ...chip, text: `${value} ${unit}`, label: backText(next.at, now) }
    }
    case 'pool': {
      const pool = poolOf(content, item.of)
      return pool ? { ...chip, label: pool.name, text: pool.left === null ? '—' : `${Math.round(pool.left)}%`, pressing: levelOf(pool.left, content.low) !== 'plain' } : null
    }
    case 'proxy': {
      const proxy = proxyOf(content, item.of)
      if (!proxy) return null
      const wrong = proxy.state === 'down' || proxy.state === 'held'
      return { ...chip, flag: proxy.country, label: proxy.name, text: wrong ? t(`board.proxy.${proxy.state}`) : proxy.ms === null ? '—' : `${Math.round(proxy.ms)} ms`, pressing: wrong }
    }
    case 'gate':
      return content.gateway && { ...chip, text: content.gateway.today.toLocaleString('en') }
  }
}

const chips = computed(() => props.items.flatMap((item) => chipOf(item) ?? []).slice(0, MOST))
</script>

<template>
  <div class="pill glass">
    <span v-for="chip in chips" :key="chip.id" class="chip">
      <Flag v-if="chip.flag" :country="chip.flag" size="xs" />
      <Icon v-else :name="chip.icon" :size="16" />
      <span class="tp-visually-hidden">{{ chip.label }}</span>
      <b :class="{ pressing: chip.pressing }">{{ chip.text }}</b>
    </span>
    <span v-if="!chips.length" class="chip"><Icon name="cards" :size="16" />{{ t('board.title') }}</span>
  </div>
</template>

<style scoped>
.pill {
  position: relative;
  display: flex;
  align-items: center;
  gap: 13px;
  width: max-content;
  height: 38px;
  padding: 0 15px;
  border-radius: 19px;
  white-space: nowrap;
}

.chip {
  display: flex;
  align-items: center;
  gap: 6px;
}
</style>
