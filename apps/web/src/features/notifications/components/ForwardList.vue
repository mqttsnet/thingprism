<script setup lang="ts">
import { computed, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { listText, t } from '@/shared/i18n/text'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import AsyncState from '@/shared/ui/AsyncState.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Category } from '../api'
import { placeName, useForwards, type ForwardTarget } from '../forwards'
import ForwardKindsSheet from './ForwardKindsSheet.vue'
import ForwardSheet from './ForwardSheet.vue'

/** Where notifications go when nobody is at the computer. */
const props = defineProps<{ workspaceId: string; kinds: readonly Category[] }>()
const forwards = useForwards(computed(() => props.workspaceId))
const adding = ref(false)
const choosing = ref<string | null>(null)
const chosenPlace = computed(() => forwards.places.value.find((p) => p.id === choosing.value))

/** Many kinds are only counted: the list of all of them would be longer than the row. */
const NAMED = 3
function kindsOf(place: ForwardTarget): string {
  const names = props.kinds.filter((kind) => place.categories.includes(kind)).map((kind) => t(`notifications.categories.${kind}.label`))
  if (!names.length) return t('notifications.forward.nothing')
  return names.length > NAMED ? t('notifications.forward.kinds', { count: names.length }) : listText(names)
}

function stateOf(place: ForwardTarget): string {
  if (!place.enabled) return t('notifications.forward.off')
  if (place.stopped) return t('notifications.forward.stopped', { why: reasonText(place.error) })
  return place.error ? reasonText(place.error) : t('notifications.forward.after', { kinds: kindsOf(place) })
}

async function tryOne(place: ForwardTarget) {
  const done = await attempt(forwards.test(place.id), t('common.failed'))
  if (!done) return
  if (done.value.error) toastError(reasonText(done.value.error))
  else toastDone(t('notifications.forward.sent', { place: placeName(place.place) }))
}

const change = (id: string, body: { enabled?: boolean; categories?: Category[] }) => attempt(forwards.change(id, body), t('common.failed'))

const actionsOf = (place: ForwardTarget): MenuAction[] => [
  { key: 'kinds', icon: 'sliders', label: t('notifications.forward.choose'), run: () => (choosing.value = place.id) },
  { key: 'test', icon: 'bell', label: t('notifications.settings.test'), run: () => void tryOne(place) },
  {
    key: 'switch',
    icon: place.enabled ? 'pause' : 'play',
    label: t(place.enabled ? 'notifications.forward.turnOff' : 'notifications.forward.turnOn'),
    run: () => void change(place.id, { enabled: !place.enabled }),
  },
  { key: 'remove', icon: 'trash', label: t('notifications.forward.remove'), run: () => void attempt(forwards.remove(place.id), t('common.failed')) },
]
</script>

<template>
  <AsyncState :query="forwards" :what="t('notifications.forward.heading')">
    <div v-for="place in forwards.places.value" :key="place.id" class="place" data-testid="forward-place">
      <Tile icon="bell" size="s" />
      <div class="words">
        <b>{{ placeName(place.place) }}</b>
        <span class="tp-sub hint">{{ place.hint }}</span>
        <p class="tp-sub" :class="{ 'tp-warn': place.enabled && place.error }">{{ stateOf(place) }}</p>
      </div>
      <ActionMenu :actions="actionsOf(place)" :label="t('notifications.forward.more', { place: placeName(place.place) })" />
    </div>
    <UiButton kind="link" icon="plus" class="add" data-testid="forward-open" @click="adding = true">{{ t('notifications.forward.add') }}</UiButton>
    <p class="tp-sub">{{ t('notifications.forward.titleOnly') }}</p>
  </AsyncState>
  <ForwardSheet v-model:open="adding" :add="forwards.add" @added="(name) => toastDone(t('notifications.forward.sent', { place: name }))" />
  <ForwardKindsSheet :place="chosenPlace" :kinds="kinds" @close="choosing = null" @change="(categories) => choosing && change(choosing, { categories })" />
</template>

<style scoped>
.place {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 58px;
  border-bottom: 1px solid var(--tp-border);
}

.words {
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 550;
}

.hint {
  margin-left: 8px;
  overflow-wrap: anywhere;
}

.add {
  margin: 8px 0 2px;
}
</style>
