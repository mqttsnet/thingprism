<script setup lang="ts">
import { ref } from 'vue'

import { t } from '@/shared/i18n/text'
import Popover from '@/shared/ui/Popover.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { colorName, useAccountColors } from '../colors'
import ColorBoard from './ColorBoard.vue'

/** The colour of an account and the way to change it: a dot in the name field, a link in the details. */
defineProps<{ look: 'dot' | 'link'; accountId?: string }>()
const model = defineModel<string>({ required: true })
const emit = defineEmits<{ commit: [color: string] }>()

const hex = useAccountColors()
const open = ref(false)
const anchor = ref<HTMLElement | null>(null)

function toggle(event: MouseEvent) {
  anchor.value = event.currentTarget as HTMLElement
  open.value = !open.value
}
</script>

<template>
  <button
    v-if="look === 'dot'"
    type="button"
    class="dot"
    :title="t('accounts.color.title')"
    :aria-label="t('accounts.color.change', { color: colorName(model) })"
    :aria-expanded="open"
    @click="toggle"
  >
    <i :style="{ background: hex(model) }" />
  </button>
  <UiButton v-else kind="link" :aria-expanded="open" :aria-label="t('accounts.color.change', { color: colorName(model) })" @click="toggle">
    {{ t('common.change') }}
  </UiButton>
  <Popover v-model:open="open" :anchor="anchor" :label="t('accounts.color.title')" :width="244">
    <ColorBoard v-model="model" :account-id="accountId" @commit="emit('commit', $event)" />
  </Popover>
</template>

<style scoped>
.dot {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: var(--tp-radius-s);
}

.dot:hover,
.dot[aria-expanded='true'] {
  background: var(--tp-soft-strong);
}

i {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

.dot:active i {
  transform: scale(0.86);
  transition-duration: 0.06s;
}
</style>
