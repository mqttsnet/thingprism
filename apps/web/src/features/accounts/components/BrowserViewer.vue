<script setup lang="ts">
import { IconArrowLeft, IconArrowRight, IconCircleCheck, IconKeyboard, IconRefresh } from '@tabler/icons-vue'
import { NAlert, NButton, NInput, NModal, NSpin, NTag, NTooltip, useMessage } from 'naive-ui'
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { errorText } from '@/shared/api/client'

import { closeSession, fetchFrame, getSession, sendInput, SESSION_LABELS, type BrowserSession, type InputAction } from '../api'

/**
 * The account's browser on its runner, shown as a picture that refreshes a few times a second.
 * Clicks, scrolling and keys go back to the page. Chinese text (input methods) goes through the
 * text box under the picture, which sends the finished text.
 */
const props = defineProps<{ workspaceId: string; sessionId: string | null; accountName: string }>()
const emit = defineEmits<{ closed: [session: BrowserSession | null] }>()
const message = useMessage()

const show = computed(() => !!props.sessionId)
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
let wheel = { dx: 0, dy: 0, x: 0, y: 0 }
let wheelTimer: number | undefined

const ended = computed(() => state.value?.status === 'closed' || state.value?.status === 'failed')
const title = computed(() => `${state.value ? SESSION_LABELS[state.value.kind] : '浏览器'} · ${props.accountName}`)

watch(
  () => props.sessionId,
  (id) => {
    stop()
    seq = 0
    state.value = null
    setFrame(null)
    if (id) void poll(id)
  },
  { immediate: true },
)

onBeforeUnmount(stop)

function stop() {
  window.clearTimeout(timer)
  timer = undefined
}

function setFrame(blob: Blob | null) {
  if (frameUrl.value) URL.revokeObjectURL(frameUrl.value)
  frameUrl.value = blob ? URL.createObjectURL(blob) : null
}

async function poll(id: string) {
  if (id !== props.sessionId) return
  try {
    const now = Date.now()
    if (!state.value || now - lastState > 2000) {
      lastState = now
      state.value = await getSession(props.workspaceId, id)
    }
    if (!ended.value) {
      const frame = await fetchFrame(props.workspaceId, id, seq)
      if (frame && id === props.sessionId) {
        seq = frame.seq
        setFrame(frame.blob)
      }
    }
  } catch (error) {
    message.error(errorText(error, '浏览器画面读取失败，稍后重试'))
  }
  if (id === props.sessionId && !ended.value) timer = window.setTimeout(() => void poll(id), 300)
}

// ---------------------------------------------------------------- input

function queue(action: InputAction) {
  if (ended.value || !props.sessionId) return
  pending.push(action)
  if (flushTimer === undefined) flushTimer = window.setTimeout(flush, 60)
}

async function flush() {
  flushTimer = undefined
  const actions = pending.splice(0, 50)
  if (!actions.length || !props.sessionId) return
  try {
    await sendInput(props.workspaceId, props.sessionId, actions)
  } catch (error) {
    message.error(errorText(error, '操作没有送达'))
  }
  if (pending.length) flushTimer = window.setTimeout(flush, 60)
}

/** Position on the page, from 0 to 1, of a mouse event on the picture. */
function point(event: MouseEvent) {
  const box = screen.value!.getBoundingClientRect()
  const clamp = (v: number) => Math.min(1, Math.max(0, v))
  return { x: clamp((event.clientX - box.left) / box.width), y: clamp((event.clientY - box.top) / box.height) }
}

function onClick(event: MouseEvent) {
  screen.value?.parentElement?.focus()
  queue({ type: 'click', ...point(event), dx: 0, dy: 0 })
}

function onWheel(event: WheelEvent) {
  const p = point(event)
  wheel = { dx: wheel.dx + event.deltaX, dy: wheel.dy + event.deltaY, ...p }
  if (wheelTimer === undefined) {
    wheelTimer = window.setTimeout(() => {
      wheelTimer = undefined
      const clamp = (v: number) => Math.max(-4000, Math.min(4000, Math.round(v)))
      queue({ type: 'scroll', x: wheel.x, y: wheel.y, dx: clamp(wheel.dx), dy: clamp(wheel.dy) })
      wheel = { dx: 0, dy: 0, x: 0, y: 0 }
    }, 100)
  }
}

const KEYS = new Set(['Enter', 'Tab', 'Escape', 'Backspace', 'Delete', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Home', 'End', 'PageUp', 'PageDown'])

function onKey(event: KeyboardEvent) {
  if (event.isComposing) return
  const mod = event.ctrlKey || event.metaKey
  let key: string | null = null
  if (mod && ['a', 'c', 'x', 'z'].includes(event.key.toLowerCase())) key = `ControlOrMeta+${event.key.toUpperCase()}`
  else if (event.key === 'Tab' && event.shiftKey) key = 'Shift+Tab'
  else if (event.key === ' ') key = 'Space'
  else if (KEYS.has(event.key)) key = event.key
  if (key) {
    event.preventDefault()
    queue({ type: 'key', key, dx: 0, dy: 0 })
    return
  }
  if (!mod && !event.altKey && event.key.length === 1) {
    event.preventDefault()
    queue({ type: 'text', text: event.key, dx: 0, dy: 0 })
  }
}

function onPaste(event: ClipboardEvent) {
  const text = event.clipboardData?.getData('text/plain')
  if (text) {
    event.preventDefault()
    queue({ type: 'text', text: text.slice(0, 4096), dx: 0, dy: 0 })
  }
}

function sendTyped(enter: boolean) {
  if (typed.value) queue({ type: 'text', text: typed.value, dx: 0, dy: 0 })
  if (enter) queue({ type: 'key', key: 'Enter', dx: 0, dy: 0 })
  typed.value = ''
}

function nav(type: 'back' | 'forward' | 'reload') {
  queue({ type, dx: 0, dy: 0 })
}

async function close() {
  if (!props.sessionId) return
  closing.value = true
  try {
    const result = ended.value ? state.value : await closeSession(props.workspaceId, props.sessionId)
    stop()
    setFrame(null)
    emit('closed', result)
  } catch (error) {
    message.error(errorText(error, '关闭失败'))
  } finally {
    closing.value = false
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="title"
    style="width: min(1180px, 96vw)"
    :mask-closable="false"
    :auto-focus="false"
    :close-on-esc="false"
    @close="close"
  >
    <div class="toolbar">
      <NTooltip>
        <template #trigger>
          <NButton quaternary circle size="small" aria-label="后退" :disabled="ended" @click="nav('back')"><IconArrowLeft :size="16" /></NButton>
        </template>
        后退
      </NTooltip>
      <NTooltip>
        <template #trigger>
          <NButton quaternary circle size="small" aria-label="前进" :disabled="ended" @click="nav('forward')"><IconArrowRight :size="16" /></NButton>
        </template>
        前进
      </NTooltip>
      <NTooltip>
        <template #trigger>
          <NButton quaternary circle size="small" aria-label="刷新页面" :disabled="ended" @click="nav('reload')"><IconRefresh :size="16" /></NButton>
        </template>
        刷新页面
      </NTooltip>
      <span class="address tp-muted" :title="state?.url ?? ''">{{ state?.page_title || state?.url || '正在打开…' }}</span>
      <NTag v-if="state?.logged_in" type="success" size="small" round data-testid="logged-in">
        <template #icon><IconCircleCheck :size="14" /></template>
        已登录
      </NTag>
      <NButton size="small" type="primary" :loading="closing" data-testid="viewer-done" @click="close">
        {{ ended ? '关闭' : '完成' }}
      </NButton>
    </div>

    <NAlert v-if="state?.status === 'failed'" type="error" :show-icon="false" class="notice">{{ state.end_reason }}</NAlert>
    <NAlert v-else-if="state?.status === 'closed'" type="info" :show-icon="false" class="notice">浏览器已关闭：{{ state.end_reason }}</NAlert>

    <div
      class="stage"
      tabindex="0"
      aria-label="账号浏览器画面，点击后可以用键盘输入"
      data-testid="browser-stage"
      @keydown="onKey"
      @paste="onPaste"
    >
      <img
        v-if="frameUrl"
        ref="screen"
        :src="frameUrl"
        alt="账号浏览器的当前画面"
        draggable="false"
        data-testid="browser-frame"
        @click="onClick"
        @wheel.prevent="onWheel"
      />
      <div v-else-if="!ended" class="waiting">
        <NSpin size="small" />
        <span>正在等执行节点打开浏览器…</span>
      </div>
    </div>

    <div class="typing">
      <IconKeyboard :size="18" class="tp-muted" />
      <NInput
        v-model:value="typed"
        size="small"
        placeholder="在这里输入中文或长文本，发送到页面上当前的输入框"
        :disabled="ended"
        aria-label="发送到页面的文字"
        @keydown.enter.prevent="sendTyped(false)"
      />
      <NButton size="small" :disabled="ended || !typed" @click="sendTyped(false)">发送</NButton>
      <NButton size="small" :disabled="ended" @click="sendTyped(true)">发送并回车</NButton>
    </div>
    <p class="hint tp-muted">点一下画面后可以直接用键盘打字；验证码、扫码等请按页面提示操作。画面有约 1 秒延迟。</p>
  </NModal>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
}

.address {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}

.notice {
  margin-bottom: 8px;
}

.stage {
  display: grid;
  place-items: center;
  min-height: 320px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  outline: none;
}

.stage:focus-visible {
  border-color: var(--tp-primary);
}

.stage img {
  display: block;
  max-width: 100%;
  max-height: 68vh;
  cursor: pointer;
  user-select: none;
}

.waiting {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 13px;
}

.typing {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}

.hint {
  margin: 6px 0 0;
  font-size: 12px;
}
</style>
