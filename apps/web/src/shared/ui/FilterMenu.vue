<script setup lang="ts">
import { computed, ref } from 'vue'

import { t } from '../i18n/text'
import IconButton from './IconButton.vue'
import PillFilter, { type PillOption } from './PillFilter.vue'
import Popover from './Popover.vue'
import UiButton from './UiButton.vue'

/**
 * How a list looks, and what it can also be narrowed and ordered by, behind one button: only what is
 * used every day stands above the list. A dot on the button tells that something is chosen in here.
 */
export interface FilterGroup {
  key: string
  label: string
  options: readonly PillOption<string>[]
  value: string
  /** The choice that changes nothing. */
  rest: string
  /** How the list looks, not what is in it: the button is not marked for it. */
  taste?: boolean
  set: (value: string) => void
}

const props = defineProps<{ groups: readonly FilterGroup[] }>()
/** A group with one answer is no choice. */
const shown = computed(() => props.groups.filter((g) => g.options.length > 1))
const chosen = computed(() => shown.value.filter((g) => !g.taste && g.value !== g.rest))

const open = ref(false)
const button = ref<InstanceType<typeof IconButton> | null>(null)
const anchor = computed(() => (button.value?.$el as HTMLElement | undefined) ?? null)

function clear() {
  for (const group of chosen.value) group.set(group.rest)
  open.value = false
}
</script>

<template>
  <span v-if="shown.length" class="filter-menu">
    <IconButton
      ref="button"
      icon="filter"
      :label="chosen.length ? t('ui.filtersOn', { count: chosen.length }) : t('ui.filters')"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click="open = !open"
    />
    <i v-if="chosen.length" class="mark" aria-hidden="true" />
    <Popover v-model:open="open" :anchor="anchor" :label="t('ui.filters')" :width="340">
      <div class="groups">
        <section v-for="group in shown" :key="group.key">
          <h2 class="tp-sub">{{ group.label }}</h2>
          <PillFilter :model-value="group.value" :options="group.options" :label="group.label" names class="choices" @update:model-value="group.set" />
        </section>
        <UiButton v-if="chosen.length" kind="link" @click="clear">{{ t('ui.filtersClear') }}</UiButton>
      </div>
    </Popover>
  </span>
</template>

<style scoped>
.filter-menu {
  position: relative;
  display: inline-grid;
}

.mark {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--tp-secondary);
  box-shadow: 0 0 0 2px var(--tp-surface);
  pointer-events: none;
}

.groups {
  display: grid;
  gap: 14px;
  justify-items: start;
  padding: 8px;
}

h2 {
  margin-bottom: 6px;
  font-weight: 500;
}

.choices {
  --tp-pill-height: 30px;
}
</style>
