<script setup lang="ts">
import { IonButton, IonFooter, IonInput, IonItem, IonList, IonNote, IonSpinner, IonToolbar, useIonRouter } from '@ionic/vue'
import { IconArrowLeft, IconRefresh, IconSend } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { closeSession, fetchFrame, getSession, sendInput, type BrowserSession, type InputAction } from '@/features/accounts/api'

import { failed } from '../lib/feedback'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * 远程接管: the account's browser on its runner, as a picture refreshed a few times a second. Tap
 * to click, drag to scroll, type in the field below (input methods included). Used to log in
 * (scan-code login: take a screenshot and pick it in the platform app's scanner), answer a
 * platform's verification, or publish a filled-in post.
 */
const { t } = useI18n()
const route = useRoute()
const ionRouter = useIonRouter()
const current = useCurrentWorkspace()
const client = useQueryClient()
const sessionId = computed(() => String(route.params.sessionId))
const back = computed(() =>
  route.params.jobId ? `/jobs/${String(route.params.jobId)}` : `/accounts/${String(route.params.accountId)}`,
)

const state = ref<BrowserSession | null>(null)
const frameUrl = ref<string | null>(null)
const screen = ref<HTMLImageElement | null>(null)
const typed = ref('')
const closing = ref(false)
let seq = 0
let timer: number | undefined
let lastState = 0
let pending: InputAction[] = []
let flushTimer: number | undefined
let alive = true

const ended = computed(() => state.value?.status === 'closed' || state.value?.status === 'failed')

function setFrame(blob: Blob | null) {
  if (frameUrl.value) URL.revokeObjectURL(frameUrl.value)
  frameUrl.value = blob ? URL.createObjectURL(blob) : null
}

async function poll() {
  if (!alive) return
  try {
    const now = Date.now()
    if (!state.value || now - lastState > 2000) {
      lastState = now
      state.value = await getSession(current.id, sessionId.value)
    }
    if (!ended.value) {
      const frame = await fetchFrame(current.id, sessionId.value, seq)
      if (frame) {
        seq = frame.seq
        setFrame(frame.blob)
      }
    }
  } catch {
    // A missed frame is shown by the next one.
  }
  if (alive && !ended.value) timer = window.setTimeout(() => void poll(), 350)
}

watch(
  sessionId,
  () => {
    seq = 0
    state.value = null
    setFrame(null)
    window.clearTimeout(timer)
    void poll()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  alive = false
  window.clearTimeout(timer)
  setFrame(null)
  void client.invalidateQueries({ queryKey: ['accounts'] })
})

function queue(action: InputAction) {
  if (ended.value) return
  pending.push(action)
  if (flushTimer === undefined) flushTimer = window.setTimeout(flush, 60)
}

async function flush() {
  flushTimer = undefined
  const actions = pending.splice(0, 50)
  if (!actions.length) return
  try {
    await sendInput(current.id, sessionId.value, actions)
  } catch (error) {
    await failed(error, t('browser.inputFailed'))
  }
  if (pending.length) flushTimer = window.setTimeout(flush, 60)
}

/** Where on the remote page (0 to 1) a point of the picture is. */
function point(x: number, y: number) {
  const box = screen.value!.getBoundingClientRect()
  const clamp = (v: number) => Math.min(1, Math.max(0, v))
  return { x: clamp((x - box.left) / box.width), y: clamp((y - box.top) / box.height) }
}

let drag: { x: number; y: number; lastY: number; moved: boolean } | null = null

function down(event: PointerEvent) {
  drag = { x: event.clientX, y: event.clientY, lastY: event.clientY, moved: false }
}

function move(event: PointerEvent) {
  if (!drag || !screen.value) return
  const dy = drag.lastY - event.clientY
  if (Math.abs(event.clientY - drag.y) > 10) drag.moved = true
  if (drag.moved && Math.abs(dy) > 8) {
    // The picture is smaller than the page: scroll by the distance on the page.
    const scale = screen.value.naturalHeight / Math.max(1, screen.value.clientHeight)
    queue({ type: 'scroll', ...point(drag.x, drag.y), dx: 0, dy: Math.round(dy * scale) })
    drag.lastY = event.clientY
  }
}

function up(event: PointerEvent) {
  if (drag && !drag.moved) queue({ type: 'click', ...point(event.clientX, event.clientY), dx: 0, dy: 0 })
  drag = null
}

function sendTyped(enter: boolean) {
  if (typed.value) queue({ type: 'text', text: typed.value.slice(0, 4096), dx: 0, dy: 0 })
  if (enter) queue({ type: 'key', key: 'Enter', dx: 0, dy: 0 })
  typed.value = ''
}

async function close() {
  closing.value = true
  try {
    if (!ended.value) state.value = await closeSession(current.id, sessionId.value)
  } catch (error) {
    await failed(error, t('browser.closeFailed'))
  } finally {
    closing.value = false
    await client.invalidateQueries({ queryKey: ['accounts'] })
    await client.invalidateQueries({ queryKey: ['publish-job'] })
    if (ionRouter.canGoBack()) ionRouter.back()
    else ionRouter.navigate(back.value, 'back', 'replace')
  }
}

const result = computed(() => {
  const s = state.value
  if (!s || !ended.value) return ''
  if (s.logged_in === true) return t('browser.loggedIn')
  if (s.status === 'failed') return s.end_reason || t('browser.failed')
  return s.end_reason || t('browser.closed')
})
</script>

<template>
  <Page :title="t(`browser.kinds.${state?.kind ?? 'takeover'}`)" :back="back" :back-text="t('common.back')" plain>
    <template #end>
      <IonButton :strong="true" :disabled="closing" data-testid="phone-browser-done" @click="close">{{ t('common.done') }}</IonButton>
    </template>

    <div class="screen-wrap">
      <img
        v-if="frameUrl"
        ref="screen"
        :src="frameUrl"
        class="screen"
        :alt="state?.page_title ?? ''"
        data-testid="phone-browser-screen"
        @pointerdown="down"
        @pointermove="move"
        @pointerup="up"
        @pointercancel="drag = null"
      />
      <div v-else-if="!ended" class="waiting">
        <IonSpinner />
        <p class="muted">{{ state?.status === 'open' ? t('browser.loading') : t('browser.starting') }}</p>
      </div>
      <p v-if="result" class="result">{{ result }}</p>
    </div>
    <p v-if="!ended" class="group-footer hint">{{ state?.kind === 'login' ? t('browser.loginHint') : t('browser.hint') }}</p>

    <template #footer>
      <IonFooter v-if="!ended">
        <IonToolbar>
          <IonList lines="none" class="typing">
            <IonItem>
              <IonButton slot="start" fill="clear" :aria-label="t('browser.back')" @click="queue({ type: 'back', dx: 0, dy: 0 })">
                <IconArrowLeft :size="22" />
              </IonButton>
              <IonButton slot="start" fill="clear" :aria-label="t('browser.reload')" @click="queue({ type: 'reload', dx: 0, dy: 0 })">
                <IconRefresh :size="22" />
              </IonButton>
              <IonInput v-model="typed" :placeholder="t('browser.type')" enterkeyhint="send" @keyup.enter="sendTyped(true)" />
              <IonButton slot="end" fill="clear" :disabled="!typed" :aria-label="t('browser.send')" @click="sendTyped(false)">
                <IconSend :size="22" />
              </IonButton>
            </IonItem>
          </IonList>
          <IonNote v-if="state?.page_title" class="page-title">{{ state.page_title }}</IonNote>
        </IonToolbar>
      </IonFooter>
    </template>
  </Page>
</template>

<style scoped>
.screen-wrap {
  padding: 8px;
  background: var(--tp-media);
  min-height: 40vh;
}

.screen {
  display: block;
  width: 100%;
  border-radius: 6px;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: default;
}

.waiting {
  display: grid;
  place-items: center;
  gap: 8px;
  min-height: 40vh;
}

.result {
  margin: 16px;
  color: var(--tp-on-media);
  text-align: center;
}

.hint {
  margin: 12px 20px;
}

.typing {
  padding: 0;
}

.page-title {
  display: block;
  padding: 0 16px 6px;
  font-size: 12px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
</style>
