<script setup lang="ts">
import { ref } from 'vue'

import { t } from '../i18n/text'
import Icon from './Icon.vue'
import LeftRing from './LeftRing.vue'
import type { NoticeAction, NoticeFace } from './notices'
import { useSwipeOff } from './useSwipeOff'

/**
 * A notification as the system shows its own: who it is about, whose that is, one line, and what one can do.
 * It is put away by a swipe to the right, by hand or with two fingers, by the ✕ that comes with the pointer or
 * the focus, and with Delete. One that has to be answered (`stays`) gives way a little and comes back.
 */
const props = withDefaults(
  defineProps<{
    face: NoticeFace
    time?: string
    actions?: readonly NoticeAction[]
    /** It floats over the page. */
    floating?: boolean
    /** It leads somewhere. */
    leads?: boolean
    stays?: boolean
  }>(),
  { time: undefined, actions: () => [] },
)
const emit = defineEmits<{ open: []; away: []; act: [action: NoticeAction] }>()

const card = ref<HTMLElement | null>(null)
useSwipeOff(card, { may: () => !props.stays, away: () => emit('away') })

function onKey(event: KeyboardEvent) {
  if (props.stays || (event.key !== 'Delete' && event.key !== 'Backspace')) return
  event.preventDefault()
  emit('away')
}
</script>

<template>
  <article ref="card" class="card" :class="{ floating, 'tp-pop': floating, leads }" @keydown="onKey">
    <span class="sign" :class="face.tint" aria-hidden="true">
      <Icon :name="face.icon ?? 'bell'" :size="face.tint ? 19 : 21" />
      <span v-if="face.dot && !face.tint" class="dot" :style="{ background: face.dot }" />
    </span>
    <div class="words">
      <component :is="leads ? 'button' : 'div'" :type="leads ? 'button' : undefined" class="said" @click="leads && emit('open')">
        <span class="head">
          <b>{{ face.title }}</b>
          <span v-if="face.whose" class="whose">{{ face.whose }}</span>
          <span v-if="time" class="time">{{ time }}</span>
        </span>
        <span v-if="face.text" class="line">{{ face.text }}</span>
      </component>
      <div v-if="actions.length" class="actions">
        <button v-for="action in actions" :key="action.label" type="button" :class="{ main: action.main }" @click="emit('act', action)">
          {{ action.label }}<span class="tp-visually-hidden">{{ t('ui.rowName', { name: face.title }) }}</span>
        </button>
      </div>
      <!-- What moves along with the card and is pressed by itself. -->
      <slot />
    </div>
    <LeftRing v-if="floating && typeof face.left === 'number'" :left="face.left" />
    <button v-if="!stays" type="button" class="away" :aria-label="t('ui.putAway', { name: face.title })" @click="emit('away')">
      <Icon name="x" :size="11" />
    </button>
  </article>
</template>

<style scoped>
.card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 11px 12px;
  border-radius: var(--tp-radius-l);
  background: var(--tp-notice, var(--tp-surface));
  box-shadow: var(--tp-notice-shadow, var(--tp-raised-shadow));
  touch-action: pan-y;
  font-size: 13.5px;
  line-height: 1.4;
}

/* The words of a card are not there to be marked, and a drag would mark them. */
.card,
.said {
  user-select: none;
  -webkit-user-select: none;
}

.sign {
  position: relative;
  display: grid;
  flex: none;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: calc(10px * var(--tp-corner));
  background: var(--tp-surface);
  box-shadow: 0 0 0 0.5px color-mix(in srgb, var(--tp-text) 16%, transparent);
}

.sign:is(.wait, .good, .bad, .info) {
  color: var(--tp-knob);
  box-shadow: none;
}

.wait {
  background: var(--tp-tint-wait);
}

.good {
  background: var(--tp-tint-good);
}

.bad {
  background: var(--tp-tint-bad);
}

.info {
  background: var(--tp-tint-info);
}

.dot {
  position: absolute;
  right: -2px;
  bottom: -2px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  box-shadow: 0 0 0 2px var(--tp-notice-ring, var(--tp-surface));
}

.words {
  flex: 1;
  min-width: 0;
}

.said {
  display: block;
  width: 100%;
}

/* A press anywhere on the card is a press on its words; its buttons lie above. */
.leads .said::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
}

.leads .said:focus-visible {
  outline: none;
}

.leads .said:focus-visible::after {
  outline: 2px solid var(--tp-focus);
  outline-offset: -1px;
  border-radius: var(--tp-radius-l);
}

.head {
  display: flex;
  align-items: baseline;
  gap: 6px;
}

/* Who it is about stands there whole, unless it takes most of the line; whose it is gives way first. */
b {
  overflow: hidden;
  flex: none;
  max-width: 66%;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.whose {
  overflow: hidden;
  flex: 0 1 auto;
  min-width: 0;
  color: var(--tp-text-muted);
  font-size: 12.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.time {
  flex: none;
  margin-left: auto;
  padding-left: 6px;
  color: var(--tp-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.line {
  display: block;
  overflow-wrap: anywhere;
  text-wrap: pretty;
}

.actions {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  width: max-content;
  max-width: 100%;
  margin-top: 8px;
}

.actions button {
  overflow: hidden;
  max-width: 100%;
  height: 28px;
  padding: 0 13px;
  border-radius: 14px;
  background: color-mix(in srgb, var(--tp-text) 9%, transparent);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    filter 0.16s;
}

.actions button:hover {
  filter: brightness(0.96);
}

.actions button:active {
  transform: scale(0.96);
  transition-duration: 0.06s;
}

/* A finger needs more room than a pointer. */
@media (pointer: coarse) {
  .actions button {
    height: 34px;
    padding: 0 15px;
    border-radius: 17px;
  }
}

.actions .main {
  background: var(--tp-answer);
  color: var(--tp-knob);
}

.away {
  position: absolute;
  top: -7px;
  left: -7px;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--tp-surface);
  color: var(--tp-text-muted);
  box-shadow: var(--tp-raised-shadow), 0 0 0 0.5px color-mix(in srgb, var(--tp-text) 18%, transparent);
  opacity: 0;
  transform: scale(0.7);
  transition:
    opacity 0.16s,
    transform 0.2s var(--tp-spring);
}

/* Easier to hit than it looks. */
.away::before {
  content: '';
  position: absolute;
  inset: -6px;
}

.away:focus-visible,
.card:hover > .away {
  opacity: 1;
  transform: none;
}

/* A finger hovers over nothing: there it is the swipe, and the button for whoever cannot see it. */
@media (hover: none) {
  .card:hover > .away:not(:focus-visible) {
    opacity: 0;
    pointer-events: none;
  }
}

/* Over the page: glass with light on its edge, as the system's banners. */
.floating {
  border-radius: calc(20px * var(--tp-corner));
  background: color-mix(in srgb, var(--tp-surface) 78%, transparent);
  box-shadow: var(--tp-pop-shadow);
  backdrop-filter: blur(30px) saturate(1.9);
}

.floating::before {
  --light: color-mix(in srgb, var(--tp-knob) calc(95% * var(--tp-sheen)), transparent);

  content: '';
  position: absolute;
  inset: 0;
  padding: 1px;
  border-radius: inherit;
  background: linear-gradient(135deg, var(--light), transparent 34%, transparent 66%, var(--light));
  mask:
    linear-gradient(#000 0 0) content-box exclude,
    linear-gradient(#000 0 0);
  pointer-events: none;
}

.floating .main {
  background: color-mix(in srgb, var(--tp-surface) 86%, transparent);
  color: inherit;
  box-shadow: 0 0 0 0.5px color-mix(in srgb, var(--tp-text) 14%, transparent), var(--tp-raised-shadow);
}

:root[data-glass='off'] .floating {
  background: var(--tp-surface);
  backdrop-filter: none;
}

:root[data-glass='off'] .floating .main {
  background: var(--tp-soft-strong);
  box-shadow: none;
}
</style>
