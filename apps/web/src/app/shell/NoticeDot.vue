<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'

import type { NavEntry } from '../navigation'

/** A dot at a page with something new: a version that can be installed. */
const props = defineProps<{ page: Pick<NavEntry, 'notice'> }>()
const notice = props.page.notice?.()
const shown = computed(() => notice?.value ?? false)
</script>

<template>
  <i v-if="shown" class="dot" role="img" :aria-label="t('nav.isNew')" />
</template>

<style scoped>
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--tp-secondary);
}
</style>
