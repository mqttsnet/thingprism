<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import { agoText } from '@/shared/lib/time'
import NoticeCard from '@/shared/ui/NoticeCard.vue'

import type { Entry } from '../entries'

/** Several of a kind that came one after the other: the newest on top, the others below it until it is opened. */
const props = defineProps<{ entries: readonly Entry[]; now: Date }>()
const emit = defineEmits<{ open: [entry: Entry]; away: [entry: Entry] }>()

const opened = ref(false)
const root = ref<HTMLElement | null>(null)
const more = computed(() => props.entries.length - 1)
const shown = computed(() => (opened.value ? props.entries : props.entries.slice(0, 1)))
const kind = computed(() => t(`notifications.categories.${props.entries[0]!.kind}.label`))

async function turn() {
  opened.value = !opened.value
  await nextTick()
  // The button that was pressed is gone: the one that takes it back is where the keyboard goes on.
  root.value?.querySelector<HTMLElement>('.turn')?.focus({ preventScroll: true })
}
</script>

<template>
  <div ref="root" class="stack" :class="{ closed: more && !opened }" role="group" :aria-label="kind">
    <button v-if="opened && more" type="button" class="turn less" aria-expanded="true" @click="turn">{{ t('notifications.less') }}</button>
    <TransitionGroup name="away">
      <NoticeCard
        v-for="entry in shown"
        :key="entry.key"
        :face="entry.face"
        :time="entry.at ? agoText(entry.at, now) : undefined"
        leads
        :data-testid="entry.announcement ? 'announcement-card' : 'notification-item'"
        @open="emit('open', entry)"
        @away="emit('away', entry)"
      >
        <button v-if="more && !opened" type="button" class="turn more" aria-expanded="false" data-testid="notification-more" @click="turn">
          {{ t('notifications.more', { count: more, kind }) }}
        </button>
      </NoticeCard>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.stack {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 7px;
}

/* The edge of the next card shows below the first. */
.closed {
  margin-bottom: 6px;
}

.closed::after {
  content: '';
  position: absolute;
  right: 12px;
  bottom: -6px;
  left: 12px;
  height: 22px;
  border-radius: 0 0 var(--tp-radius-card) var(--tp-radius-card);
  background: var(--tp-notice, var(--tp-surface));
  box-shadow: var(--tp-notice-shadow, var(--tp-raised-shadow));
  opacity: 0.62;
}

.closed > .card {
  z-index: 1;
}

.turn {
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.turn:hover {
  color: var(--tp-text);
}

/* Above the press on the whole card. */
.more {
  position: relative;
  display: block;
  margin-top: 5px;
}

.more::before {
  content: '';
  position: absolute;
  inset: -4px -12px -11px;
}

.less {
  justify-self: end;
  margin-right: 8px;
}

.away-move,
.away-enter-active {
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    opacity 0.2s;
}

.away-enter-from {
  opacity: 0;
}

.away-leave-active {
  position: absolute;
  visibility: hidden;
}
</style>
