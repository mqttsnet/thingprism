<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { BoardItem } from '../../content'
import { countdown, nextReset } from '../figures'
import { useBoardView } from '../view'

/** How long until the next quota comes back. */
defineProps<{ item: BoardItem }>()
const { view } = useBoardView()
const next = computed(() => nextReset(view.value.content, view.value.now))
const left = computed(() => next.value && countdown(next.value.at, view.value.now))
</script>

<template>
  <template v-if="next && left">
    <p class="head"><Icon :name="next.account.vendor" :size="18" /><b class="tp-ellipsis">{{ next.account.name }}</b></p>
    <p class="big">{{ left.value }}<em>{{ left.unit }}</em></p>
    <p class="note">{{ t('board.reset.until') }}</p>
  </template>
  <template v-else>
    <p class="heading">{{ t('board.kinds.reset.name') }}</p>
    <p class="note">{{ t(view.content.accounts.length ? 'board.reset.none' : 'board.noAccounts') }}</p>
  </template>
</template>
