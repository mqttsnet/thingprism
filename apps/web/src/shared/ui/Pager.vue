<script setup lang="ts">
import { computed } from 'vue'

import { t } from '../i18n/text'
import IconButton from './IconButton.vue'

/** Leafs through a long list; the first page is 0. Not there while everything fits on one. */
const props = defineProps<{ total: number; size: number }>()
const page = defineModel<number>({ required: true })
const pages = computed(() => Math.ceil(props.total / props.size))
</script>

<template>
  <nav v-if="pages > 1" class="pager tp-sub tp-number" :aria-label="t('ui.pages')">
    <IconButton icon="back" :label="t('ui.previousPage')" :disabled="page === 0" @click="page -= 1" />
    {{ page + 1 }} / {{ pages }}
    <IconButton icon="next" :label="t('ui.nextPage')" :disabled="page + 1 >= pages" @click="page += 1" />
  </nav>
</template>

<style scoped>
.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  margin-top: 12px;
}
</style>
