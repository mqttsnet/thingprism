<script setup lang="ts">
import { computed } from 'vue'

import { tintOf } from '../../icons/tints'
import { t } from '../../i18n/text'
import Flag from '../Flag.vue'
import Icon from '../Icon.vue'
import IconButton from '../IconButton.vue'
import { RowOf } from '../row'
import StatusDot from '../StatusDot.vue'
import UiButton from '../UiButton.vue'
import UiSwitch from '../UiSwitch.vue'
import CardBlocks from './CardBlocks.vue'
import { levelOf } from '../levels'
import type { CardAction, CardBlock, CardModel } from './types'

/**
 * The one card of this app: who it is, what it has to say, how it is and what to do. Everything it shows is in
 * its model; what only one page has goes into a slot: `face`, `badges`, `sub`, `corner`, `block-<name>`, `state` and
 * `actions`.
 */
const props = defineProps<{
  model: CardModel
  /** Its details are open beside the list. */
  current?: boolean
  /** Whether it is selected; left out where nothing can be. */
  selected?: boolean
  /** What the box to select it is called. */
  selectLabel?: string
  /** A press on it leads somewhere. */
  opens?: boolean
}>()
const emit = defineEmits<{ open: []; select: [on: boolean] }>()

const tint = computed(() => tintOf(props.model.tint ?? props.model.icon))
const ring = computed(() => props.model.ring ?? null)
const blocks = computed(() => (props.model.blocks ?? []).filter((block): block is CardBlock => !!block))
const actions = computed(() => (props.model.actions ?? []).filter((action): action is CardAction => !!action))
const RADIUS = 19.6
</script>

<template>
  <li
    class="tp-card"
    :class="[model.tone, { current, opens, 'tp-flows': model.live }]"
    :style="{ '--tp-card-tint-light': tint.light, '--tp-card-tint-dark': tint.dark }"
    @click="opens && emit('open')"
  >
    <div class="tp-card-head">
      <span class="tp-card-mark" :class="ring && ['ringed', levelOf(ring.left, ring.low)]" :title="ring?.label">
        <svg v-if="ring" class="tp-card-ring" viewBox="0 0 44 44" aria-hidden="true">
          <circle cx="22" cy="22" :r="RADIUS" />
          <circle v-if="ring.left > 0" class="left" cx="22" cy="22" :r="RADIUS" pathLength="100" :stroke-dashoffset="100 - ring.left" />
        </svg>
        <span v-if="ring" class="tp-visually-hidden">{{ ring.label }}</span>
        <span class="tp-card-face">
          <slot name="face"><Flag v-if="model.flag" :country="model.flag" :size="ring ? 's' : 'l'" /><Icon v-else :name="model.icon" :size="ring ? 18 : 22" /></slot>
        </span>
      </span>
      <label v-if="selected !== undefined" class="tp-card-pick" @click.stop>
        <input type="checkbox" class="tp-checkbox" :checked="selected" :aria-label="selectLabel ?? model.title" @change="emit('select', !selected)" />
      </label>
      <div class="tp-card-who">
        <div class="tp-card-title">
          <component :is="opens ? 'button' : 'b'" :type="opens ? 'button' : undefined" class="tp-card-open" :title="model.title" :aria-current="current || undefined" @click.stop="opens && emit('open')">{{ model.title }}</component>
          <template v-for="badge in model.badges" :key="badge.text">
            <button v-if="badge.press" type="button" class="tp-card-badge" :class="badge.kind" :title="badge.title" @click.stop="badge.press">{{ badge.text }}</button>
            <span v-else class="tp-card-badge" :class="badge.kind" :title="badge.title">{{ badge.text }}</span>
          </template>
          <slot name="badges" />
        </div>
        <p v-if="model.sub || $slots.sub" class="tp-card-sub" :class="{ code: model.code }" :title="model.sub">
          <slot name="sub">{{ model.sub }}</slot>
        </p>
      </div>
      <div v-if="model.pin || model.toggle || $slots.corner" class="tp-card-corner" @click.stop>
        <slot name="corner" />
        <button v-if="model.pin" type="button" class="tp-card-pin" :title="model.pin.label" :aria-label="t('ui.ofRow', { label: model.pin.label, name: model.title })" @click="model.pin.press"><Icon name="pin" :size="14" /></button>
        <UiSwitch v-if="model.toggle" :model-value="model.toggle.on" :label="model.toggle.label" :disabled="model.toggle.disabled" @update:model-value="model.toggle.change" />
      </div>
    </div>

    <CardBlocks v-if="blocks.length" :blocks="blocks" :name="model.title">
      <template v-for="(_, name) in $slots" :key="name" #[name]><slot :name="name" /></template>
    </CardBlocks>

    <div v-if="model.state || actions.length || $slots.state || $slots.actions" class="tp-card-foot">
      <div v-if="model.state || $slots.state" class="tp-card-state" :title="model.state?.title">
        <slot name="state">
          <template v-if="model.state">
            <i v-if="model.state.live" class="tp-card-live"><StatusDot :tone="model.state.tone" /></i>
            <StatusDot v-else :tone="model.state.tone" />
            <span>{{ model.state.text }}</span>
          </template>
        </slot>
      </div>
      <div class="tp-card-actions" @click.stop>
        <slot name="actions">
          <RowOf :name="model.title">
            <template v-for="action in actions" :key="action.label">
              <UiButton v-if="action.kind === 'main' || action.kind === 'hot'" size="s" :kind="action.kind === 'hot' ? 'primary' : 'soft'" :icon="action.icon" :loading="action.loading" :disabled="action.disabled" @click="action.press">{{ action.label }}</UiButton>
              <IconButton v-else :icon="action.icon" :label="action.label" :loading="action.loading" :disabled="action.disabled" @click="action.press" />
            </template>
          </RowOf>
        </slot>
      </div>
    </div>
  </li>
</template>
