<script setup lang="ts">
import { t } from '../i18n/text'
import { closeNotice, notices, noticesHeld, type Notice, type NoticeAction } from './notices'
import Tile from './Tile.vue'
import UiButton from './UiButton.vue'

/** Shows the cards of ./notices.ts, once per page (App.vue). They come from the right and leave there. */
const actionsOf = (notice: Notice): readonly NoticeAction[] => notice.actions ?? [{ label: t('common.ok') }]

function answer(notice: Notice, action: NoticeAction) {
  closeNotice(notice.id)
  action.run?.()
}
</script>

<template>
  <Teleport to="body">
    <TransitionGroup tag="div" name="notice" class="notices" aria-live="polite">
      <article v-for="notice in noticesHeld ? [] : notices" :key="notice.id" class="notice tp-pop" role="alertdialog" :aria-label="notice.title">
        <Tile :icon="notice.icon ?? 'bell'" />
        <div class="words">
          <b>{{ notice.title }}</b>
          <p v-if="notice.text">{{ notice.text }}</p>
          <div class="actions">
            <UiButton
              v-for="action in actionsOf(notice)"
              :key="action.label"
              size="s"
              :kind="action.main ? 'ink' : 'soft'"
              @click="answer(notice, action)"
            >
              {{ action.label }}
            </UiButton>
          </div>
        </div>
      </article>
    </TransitionGroup>
  </Teleport>
</template>

<style scoped>
.notices {
  position: fixed;
  top: 56px;
  right: 14px;
  z-index: var(--tp-z-notice);
  display: grid;
  gap: 10px;
  width: min(360px, calc(100vw - 28px));
  pointer-events: none;
}

.notice {
  display: flex;
  gap: 12px;
  padding: 14px;
  border-radius: var(--tp-radius-l);
  background: var(--tp-surface);
  box-shadow: var(--tp-pop-shadow);
  pointer-events: auto;
}

.words {
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}

p {
  margin: 2px 0 0;
  color: var(--tp-text-muted);
  font-size: 13px;
  white-space: pre-line;
}

.actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.notice-move,
.notice-enter-active,
.notice-leave-active {
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    opacity 0.2s;
}

.notice-enter-from,
.notice-leave-to {
  opacity: 0;
  transform: translateX(calc(100% + 20px));
}

.notice-leave-active {
  position: absolute;
  width: 100%;
}

@media (max-width: 760px) {
  .notices {
    top: calc(env(safe-area-inset-top) + 8px);
  }
}
</style>
