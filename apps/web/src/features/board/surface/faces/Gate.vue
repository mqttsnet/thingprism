<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'

import type { BoardItem } from '../../content'
import Curve from '../Curve.vue'
import { useBoardView } from '../view'

/** What other programs asked our gateway for today. */
defineProps<{ item: BoardItem }>()
const { view } = useBoardView()
const gateway = computed(() => view.value.content.gateway)
</script>

<template>
  <p class="heading">{{ t('board.kinds.gate.name') }}</p>
  <template v-if="gateway">
    <p class="big">{{ gateway.today.toLocaleString('en') }}</p>
    <Curve v-if="gateway.hours.length" :values="gateway.hours" color="var(--tp-board-now)" />
  </template>
  <p v-else class="note">{{ t('board.gate.off') }}</p>
</template>
