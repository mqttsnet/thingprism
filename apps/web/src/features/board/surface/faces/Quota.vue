<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { BoardItem } from '../../content'
import Bar from '../Bar.vue'
import { accountOf, backText, levelOf, standingOf } from '../figures'
import Ring from '../Ring.vue'
import { useBoardView } from '../view'

/** One account: what is left, and when there will be more. */
const props = defineProps<{ item: BoardItem }>()
const { view, colour } = useBoardView()

const account = computed(() => accountOf(view.value.content, props.item.of))
const standing = computed(() => account.value && standingOf(account.value, view.value.content.low, view.value.now))
const color = computed(() => (account.value && standing.value ? colour(account.value, standing.value.level) : ''))
/** The leading window and the long one. */
const lines = computed(() =>
  (account.value?.quotas ?? []).slice(0, 2).map((quota) => ({
    ...quota,
    percent: `${Math.round(quota.left)}%`,
    color: colour(account.value!, levelOf(quota.left, view.value.content.low)),
    back: backText(quota.resets_at, view.value.now),
  })),
)
/** What the lines of a wide card do not say: that somebody has to do something, or why there are none. */
const beside = computed(() => {
  if (!account.value || !standing.value) return ''
  const said = ['ok', 'low', 'out'].includes(account.value.state)
  return !lines.value.length || !said ? standing.value.note : ''
})
</script>

<template>
  <p v-if="!account || !standing" class="note alone">{{ t('board.noAccounts') }}</p>

  <div v-else-if="item.size !== 's'" class="wide">
    <Ring :left="standing.left" :color="color" :size="82" :width="5">
      <b class="figure" :class="{ long: standing.value.length > 4 }">{{ standing.value }}<em>{{ standing.unit }}</em></b>
    </Ring>
    <div>
      <p class="who">
        <Icon :name="account.vendor" :size="16" /><b class="tp-ellipsis">{{ account.name }}</b>
        <small v-if="beside" :class="{ pressing: standing.pressing }">{{ beside }}</small>
        <small v-else class="tp-ellipsis">{{ account.use ?? account.vendor_name }}</small>
      </p>
      <div v-for="line in lines" :key="line.label" class="line">
        <p><span>{{ line.label }}</span><b>{{ line.percent }}</b></p>
        <Bar :left="line.left" :color="line.color" />
        <small>{{ line.back }}</small>
      </div>
    </div>
  </div>

  <template v-else-if="item.draw === 'number' || (item.draw === 'bar' && !lines.length)">
    <p class="head"><Icon :name="account.vendor" :size="18" /><b class="tp-ellipsis">{{ account.name }}</b></p>
    <p class="big" :class="{ long: standing.value.length > 5 }">{{ standing.value }}<em>{{ standing.unit }}</em></p>
    <Bar v-if="standing.left !== null" :left="standing.left" :color="color" class="below" />
    <p class="note" :class="{ pressing: standing.pressing }">{{ standing.note }}</p>
  </template>

  <template v-else-if="item.draw === 'bar'">
    <p class="head"><Icon :name="account.vendor" :size="18" /><b class="tp-ellipsis">{{ account.name }}</b></p>
    <div class="two">
      <template v-for="line in lines" :key="line.label">
        <span>{{ line.label }}</span><b>{{ line.percent }}</b>
        <Bar :left="line.left" :color="line.color" />
      </template>
    </div>
  </template>

  <template v-else>
    <div class="top">
      <Ring :left="standing.left" :color="color" :size="52"><Icon :name="account.vendor" :size="18" /></Ring>
      <p class="percent" :class="{ long: standing.value.length > 4 }">{{ standing.value }}<em>{{ standing.unit }}</em></p>
    </div>
    <p class="caption">
      <b class="tp-ellipsis">{{ account.name }}</b>
      <small :class="{ pressing: standing.pressing }">{{ standing.note }}</small>
    </p>
  </template>
</template>
