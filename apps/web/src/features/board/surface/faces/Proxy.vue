<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'

import { t } from '@/shared/i18n/text'

import type { BoardItem } from '../../content'
import { proxyOf } from '../figures'
import { useBoardView } from '../view'

/** Where a proxy leads, and how fast it answers. The flags are many: they come only with this card. */
const Flag = defineAsyncComponent(() => import('@/shared/ui/Flag.vue'))

const props = defineProps<{ item: BoardItem }>()
const { view } = useBoardView()

const proxy = computed(() => proxyOf(view.value.content, props.item.of))
const wrong = computed(() => proxy.value?.state === 'down' || proxy.value?.state === 'held')
const note = computed(() => {
  const { state, place } = proxy.value!
  return state === 'ok' ? (place ?? '') : t(`board.proxy.${state}`)
})
</script>

<template>
  <p class="heading"><span class="tp-ellipsis">{{ proxy?.name ?? t('board.kinds.proxy.name') }}</span></p>
  <template v-if="proxy">
    <p class="big">{{ proxy.ms === null || proxy.state === 'down' ? '—' : Math.round(proxy.ms) }}<em v-if="proxy.ms !== null && proxy.state !== 'down'">{{ t('board.proxy.ms') }}</em></p>
    <p class="note place" :class="{ pressing: wrong }"><Flag v-if="proxy.country" :country="proxy.country" size="xs" /><span class="tp-ellipsis">{{ note }}</span></p>
  </template>
  <p v-else class="note">{{ t('board.proxy.none') }}</p>
</template>
