<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import { agoText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'
import NoticeCard from '@/shared/ui/NoticeCard.vue'

import { byDay, type Entry } from '../entries'
import { actionText, type CardDo } from '../faces'
import NoticeStack from './NoticeStack.vue'

/** 要你处理 first, each with its buttons; then what has happened today, and before. */
const props = withDefaults(defineProps<{ todos: readonly Entry[]; news: readonly Entry[]; now: Date; /** Of its headings: the title above it is one higher. */ level?: 2 | 3 }>(), { level: 2 })
const emit = defineEmits<{ open: [entry: Entry]; act: [entry: Entry, what: CardDo]; away: [entry: Entry] }>()

const days = computed(() => {
  const { today, earlier } = byDay(props.news, props.now)
  return [
    { key: 'today', stacks: today },
    { key: 'earlier', stacks: earlier },
  ].filter((day) => day.stacks.length)
})
const actionsOf = (entry: Entry) => entry.actions.map((action, at) => ({ label: actionText(action), main: at === 0, what: action.do }))

const root = ref<HTMLElement | null>(null)
/** Who puts one away with the keyboard goes on with the next one, and is told that this one is gone. */
const gone = ref('')
/** Those that are on their way out stay in the page for a moment. */
const cards = () => [...(root.value?.querySelectorAll<HTMLElement>('.card') ?? [])].filter((card) => !card.closest('.away-leave-active'))
async function putAway(entry: Entry) {
  const at = cards().findIndex((card) => card.contains(document.activeElement))
  gone.value = t('notifications.gone', { name: entry.face.title })
  emit('away', entry)
  if (at < 0) return
  await nextTick()
  const left = cards()
  const next = left[Math.min(at, left.length - 1)]
  ;(next?.querySelector<HTMLElement>('button') ?? root.value)?.focus({ preventScroll: true })
}
</script>

<template>
  <div ref="root" class="list" tabindex="-1">
    <p class="tp-visually-hidden" role="status">{{ gone }}</p>
    <section v-if="todos.length" :aria-label="t('notifications.todo.title')">
      <component :is="`h${level}`">{{ t('notifications.todo.title') }}</component>
      <NoticeCard
        v-for="entry in todos"
        :key="entry.key"
        :face="entry.face"
        :time="entry.at ? agoText(entry.at, now) : undefined"
        :actions="actionsOf(entry)"
        stays
        data-testid="todo-item"
        :data-kind="entry.todo?.kind"
        @act="(action) => emit('act', entry, (action as ReturnType<typeof actionsOf>[number]).what)"
      />
    </section>
    <section v-for="day in days" :key="day.key" :aria-label="t(`notifications.${day.key}`)">
      <component :is="`h${level}`">{{ t(`notifications.${day.key}`) }}</component>
      <TransitionGroup name="away">
        <NoticeStack v-for="stack in day.stacks" :key="stack.key" :entries="stack.entries" :now="now" @open="(entry) => emit('open', entry)" @away="putAway" />
      </TransitionGroup>
    </section>
    <div v-if="!todos.length && !news.length" class="nothing" data-testid="notifications-none">
      <Icon name="bell" :size="24" />
      <b>{{ t('notifications.noNotifications') }}</b>
      <span>{{ t('notifications.noNotificationsHint') }}</span>
    </div>
  </div>
</template>

<style scoped>
.list {
  outline: none;
}

section {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 7px;
}

h2,
h3 {
  margin: 14px 6px -1px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
  font-weight: 500;
}

.nothing {
  display: grid;
  justify-items: center;
  gap: 4px;
  padding: 44px 12px 40px;
  color: var(--tp-text-muted);
  text-align: center;
}

.nothing b {
  margin-top: 4px;
  color: var(--tp-text);
  font-weight: 600;
}

/* What was below moves up into the place of the one that has gone. */
.away-move,
.away-enter-active {
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    opacity 0.2s;
}

.away-enter-from {
  opacity: 0;
  transform: translateY(-12px);
}

.away-leave-active {
  position: absolute;
  visibility: hidden;
}
</style>
