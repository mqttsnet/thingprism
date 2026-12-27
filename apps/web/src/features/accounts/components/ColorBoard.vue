<script setup lang="ts">
import { computed, useId } from 'vue'

import { hueOf, SLOTS } from '@/app/accountColors'
import { listText, t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import { useAccounts } from '../api'
import { colorName, useAccountColors } from '../colors'

/**
 * Eight colours that stay apart for every eye, and a slider for any other. The line at the top shows
 * the choice as the overview draws it. `commit` comes when a choice is made, not while it slides.
 */
const props = defineProps<{ /** The account it is for; it does not count as somebody else's use. */ accountId?: string }>()
const model = defineModel<string>({ required: true })
const emit = defineEmits<{ commit: [color: string] }>()

const id = useId()
const accounts = useAccounts()
const hex = useAccountColors()

const slots = computed(() =>
  SLOTS.map((slot) => {
    const names = (accounts.data.value ?? []).filter((a) => a.color === slot && a.id !== props.accountId).map((a) => a.name)
    const used = names.length > 2 ? t('accounts.color.usedByMore', { names: listText(names.slice(0, 2)), count: names.length }) : listText(names)
    return { slot, name: colorName(slot), title: used ? t('accounts.color.used', { color: colorName(slot), names: used }) : colorName(slot) }
  }),
)

/** All hues as they really look in this theme. */
const scale = computed(() => `linear-gradient(90deg, ${Array.from({ length: 13 }, (_, i) => hex(`h${Math.min(359, i * 30)}`)).join(', ')})`)

function choose(color: string) {
  model.value = color
  emit('commit', color)
}
const hueAt = (event: Event) => `h${(event.target as HTMLInputElement).value}`
</script>

<template>
  <div class="board" :style="{ '--color': hex(model) }">
    <svg viewBox="0 0 212 34" aria-hidden="true">
      <path d="M4 26C70 26 80 9 150 9H204" />
      <circle cx="205" cy="9" r="4.4" />
    </svg>
    <fieldset>
      <legend class="tp-visually-hidden">{{ t('accounts.color.suggested') }}</legend>
      <label v-for="{ slot, name, title } in slots" :key="slot" :title="title" :style="{ '--color': hex(slot) }">
        <input type="radio" class="tp-visually-hidden" :name="id" :value="slot" :checked="model === slot" :aria-label="name" @change="choose(slot)" />
        <i><Icon v-if="model === slot" name="check" :size="12" /></i>
      </label>
    </fieldset>
    <label class="other">
      <span class="tp-sub">{{ t('accounts.color.other') }}</span>
      <input
        type="range"
        min="0"
        max="359"
        :value="hueOf(model)"
        :style="{ background: scale, '--thumb': hex(`h${hueOf(model)}`) }"
        @input="model = hueAt($event)"
        @change="choose(hueAt($event))"
      />
    </label>
  </div>
</template>

<style scoped>
.board {
  padding: 6px 8px 8px;
}

svg {
  display: block;
  width: 100%;
  height: 34px;
  margin-bottom: 8px;
}

path {
  fill: none;
  stroke: var(--color);
  stroke-width: 3.4;
  stroke-linecap: round;
}

circle {
  fill: var(--color);
}

fieldset {
  display: grid;
  grid-template-columns: repeat(8, 1fr);
  margin: 0;
  padding: 0;
  border: 0;
}

fieldset label {
  display: grid;
  place-items: center;
  height: 32px;
  cursor: pointer;
}

i {
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--color);
  color: var(--tp-knob);
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

label:hover i {
  transform: scale(1.14);
}

label:active i {
  transform: scale(0.92);
  transition-duration: 0.06s;
}

:checked + i {
  box-shadow:
    0 0 0 2px var(--tp-surface),
    0 0 0 3.5px var(--color);
}

:focus-visible + i {
  outline: 2px solid var(--tp-secondary);
  outline-offset: 5px;
}

.other {
  display: block;
  margin-top: 10px;
}

.other span {
  display: block;
  margin-bottom: 7px;
}

.other input {
  display: block;
  width: 100%;
  height: 12px;
  margin: 0;
  border-radius: 999px;
  cursor: pointer;
  appearance: none;
}

.other input::-webkit-slider-thumb {
  width: 20px;
  height: 20px;
  border: 3px solid var(--tp-knob);
  border-radius: 50%;
  background: var(--thumb);
  box-shadow: 0 1px 5px rgb(17 20 45 / 0.35);
  appearance: none;
}

.other input::-moz-range-thumb {
  width: 14px;
  height: 14px;
  border: 3px solid var(--tp-knob);
  border-radius: 50%;
  background: var(--thumb);
  box-shadow: 0 1px 5px rgb(17 20 45 / 0.35);
}
</style>
