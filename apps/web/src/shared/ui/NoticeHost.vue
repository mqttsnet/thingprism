<script setup lang="ts">
import { t } from '../i18n/text'
import NoticeCard from './NoticeCard.vue'
import { closeNotice, holdNotice, notices, noticesHeld, type Notice, type NoticeAction } from './notices'

/** Shows the cards of ./notices.ts, once per page (App.vue). They come from the right and leave there. */
const actionsOf = (notice: Notice): readonly NoticeAction[] => notice.actions ?? [{ label: t('common.ok') }]

function answer(notice: Notice, run?: () => void) {
  closeNotice(notice.id)
  run?.()
}
</script>

<template>
  <Teleport to="body">
    <TransitionGroup tag="div" name="notice" class="notices" aria-live="polite">
      <NoticeCard
        v-for="notice in noticesHeld ? [] : notices"
        :key="notice.id"
        class="notice"
        role="alertdialog"
        :aria-label="notice.title"
        floating
        :face="notice"
        :time="t('time.atOnce')"
        :actions="actionsOf(notice)"
        :leads="!!notice.open"
        @open="answer(notice, notice.open)"
        @act="(action) => answer(notice, action.run)"
        @away="closeNotice(notice.id)"
        @pointerenter="holdNotice(notice, true)"
        @pointerleave="holdNotice(notice, false)"
        @focusin="holdNotice(notice, true)"
        @focusout="holdNotice(notice, false)"
      />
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
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  width: min(352px, calc(100vw - 28px));
  pointer-events: none;
}

.notice {
  pointer-events: auto;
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
