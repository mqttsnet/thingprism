<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { BoardItem } from '../../content'
import Bar from '../Bar.vue'
import { comparable, standingOf } from '../figures'
import Ring from '../Ring.vue'
import { useBoardView } from '../view'

/** A few accounts side by side. */
const props = defineProps<{ item: BoardItem }>()
const { view, colour } = useBoardView()

const ROOM = { s: 4, m: 4, l: 5 }
const rows = computed(() =>
  comparable(view.value.content)
    .slice(0, ROOM[props.item.size])
    .map((account) => {
      const standing = standingOf(account, view.value.content.low, view.value.now)
      return { account, standing, color: colour(account, standing.level) }
    }),
)
</script>

<template>
  <p v-if="!rows.length" class="note alone">{{ t('board.noAccounts') }}</p>
  <template v-else-if="item.size === 'l'">
    <p class="heading">{{ t('board.kinds.quota.name') }}</p>
    <div class="list">
      <div v-for="{ account, standing, color } in rows" :key="account.id">
        <Icon :name="account.vendor" :size="18" />
        <span class="body">
          <span class="names">
            <b class="tp-ellipsis">{{ account.name }}</b>
            <small class="tp-ellipsis" :class="{ pressing: standing.pressing }">{{ standing.pressing ? standing.note : (account.use ?? t('board.idle')) }}</small>
            <b class="right">{{ standing.value }}{{ standing.unit }}</b>
          </span>
          <Bar :left="standing.left" :color="color" />
        </span>
      </div>
    </div>
  </template>
  <div v-else class="rings">
    <div v-for="{ account, standing, color } in rows" :key="account.id">
      <Ring :left="standing.left" :color="color" :size="48"><Icon :name="account.vendor" :size="17" /></Ring>
      <b :class="{ pressing: standing.pressing }">{{ standing.value }}{{ standing.unit }}</b>
      <small class="tp-ellipsis">{{ account.name }}</small>
    </div>
  </div>
</template>
