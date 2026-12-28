<script setup lang="ts">
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import IconButton from '@/shared/ui/IconButton.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { TODO_ICONS, todoDetail, type Todo } from '../todo'

/** One matter that waits for the user, with the one button that settles it or leads there. */
const props = defineProps<{ item: Todo; now: Date }>()
defineEmits<{ run: [] }>()

const { providerName, providerById, vendorIcon } = useVendors()
/** A window that waits has the picture of work; an account that of its vendor. */
const icon = computed(() => {
  const provider = props.item.kind === 'waiting' ? undefined : providerById.value.get(props.item.provider ?? '')
  return (provider && vendorIcon(provider.vendor_id)) ?? TODO_ICONS[props.item.kind]
})
const detail = computed(() => todoDetail(props.item, providerName(props.item.provider), props.now))
</script>

<template>
  <div class="row" data-testid="todo-item" :data-kind="item.kind">
    <Tile :icon="icon" />
    <span class="words">
      <b>{{ reasonText(item.title) }}</b>
      <span v-if="detail" class="tp-sub">{{ detail }}</span>
    </span>
    <span class="buttons">
      <IconButton v-if="item.url" icon="open" :label="t('notifications.todo.thePage')" @click="openExternal(item.url)" />
      <UiButton size="s" @click="$emit('run')">{{ t(`notifications.todo.actions.${item.action}`) }}</UiButton>
    </span>
  </div>
</template>

<style scoped>
.row {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  padding: 9px 8px;
}

.buttons {
  display: flex;
  align-items: center;
  gap: 2px;
}

.words {
  display: grid;
  min-width: 0;
}

b {
  font-weight: 600;
  line-height: 1.35;
  overflow-wrap: anywhere;
}
</style>
