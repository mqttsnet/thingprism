<script setup lang="ts">
import '@xterm/xterm/css/xterm.css'

import type { FitAddon } from '@xterm/addon-fit'
import type { ITheme, Terminal } from '@xterm/xterm'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useLook } from '@/app/look'
import type { ApiError } from '@/shared/api/client'
import { reportError } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'

import { terminalCache, terminalKey, type CachedTerminal, type TerminalHooks } from '../cache'
import { hiddenLinks } from '../links'
import { mayPaste } from '../paste'
import { forReader } from '../reader'
import { answerNothing } from '../silent'
import { watchScreen, type ScreenState } from '../stream'
import { screenApi, typingInto, type ScreenKey } from '../typing'

/**
 * The terminal of a window, seen and used in the page. What comes through is drawn and kept nowhere else:
 * not in a store, not in a log. While the page is hidden nothing is watched, so a notification still tells
 * its reader when the window waits.
 */
const props = defineProps<{ workspaceId: string; windowId: string; name: string }>()
const emit = defineEmits<{ state: [state: ScreenState, why?: ApiError]; leave: [] }>()

const look = useLook()
const box = ref<HTMLElement | null>(null)
/** The real address of the link under the pointer, when its text may say something else. */
const leadsTo = ref<string | null>(null)
const api = screenApi(props.workspaceId, props.windowId)
const typing = typingInto(api.type, (error) => reportError(error, t('terminal.notTyped')))

const FONT_SIZE = 13
/** After the last change of the size, not at every pixel. */
const SETTLED_MS = 250

let entry: CachedTerminal | undefined
let terminal: Terminal | undefined
let fit: FitAddon | undefined
let stream: { close: () => void } | undefined
let resizing: ResizeObserver | undefined
let settled: ReturnType<typeof setTimeout> | undefined
let told = ''
let gone = false
let refused = false
const cacheKey = terminalKey(props.workspaceId, props.windowId)

/** Its sixteen colours are the usual ones; `minimumContrastRatio` keeps them readable on our ground. */
const theme = computed<ITheme>(() => ({
  background: look.palette.soft,
  foreground: look.palette.text,
  cursor: look.palette.primary,
  cursorAccent: look.palette.soft,
  selectionBackground: look.palette.softStrong,
  selectionForeground: look.palette.text,
  scrollbarSliderBackground: look.palette.softStrong,
  scrollbarSliderHoverBackground: look.palette.textFaint,
  scrollbarSliderActiveBackground: look.palette.textFaint,
}))
const fontSize = computed(() => Math.round((FONT_SIZE * look.look.size) / 100))

const isMac = /Mac|iPhone|iPad/.test(globalThis.navigator?.platform ?? '')

/** What the browser does with a key instead of the program: copying, pasting, and the way out. */
function onKey(event: KeyboardEvent): boolean {
  if (event.type !== 'keydown') return true
  if (event.key === 'Escape' && event.shiftKey) {
    event.preventDefault()
    emit('leave')
    return false
  }
  if (event.key === 'Tab') event.preventDefault()
  const key = event.key.toLowerCase()
  if (isMac ? event.metaKey : event.ctrlKey) {
    if (key === 'v') return false
    if (key === 'c' && (isMac || event.shiftKey || terminal?.hasSelection())) return false
  }
  return true
}

async function onPaste(event: ClipboardEvent) {
  // Before xterm.js sees it: it would send several lines without asking.
  event.preventDefault()
  event.stopPropagation()
  const text = event.clipboardData?.getData('text/plain') ?? ''
  if (await mayPaste(text)) typing.text(text)
  terminal?.focus()
}

/** The same size for everybody who looks: the last one counts, so it is said only when this box changes. */
function measure() {
  clearTimeout(settled)
  settled = setTimeout(() => {
    const size = fit?.proposeDimensions()
    if (!size?.cols || !size.rows || gone) return
    const cols = Math.min(500, Math.max(20, size.cols))
    const rows = Math.min(300, Math.max(5, size.rows))
    if (told === `${cols}x${rows}`) return
    told = `${cols}x${rows}`
    // Not reached is said by the stream already.
    void api.resize(cols, rows).catch(() => (told = ''))
  }, SETTLED_MS)
}

function connect() {
  stream?.close()
  stream = undefined
  if (gone || document.visibilityState === 'hidden') return
  stream = watchScreen(api.url, {
    clear: () => terminal?.reset(),
    size: (cols, rows) => terminal?.resize(cols, rows),
    output: (bytes) => terminal?.write(bytes),
    state: (state, why) => {
      if (state === 'open') measure()
      if (state === 'refused') refused = true
      emit('state', state, why)
    },
  })
}

function bindHooks(hooks: TerminalHooks) {
  hooks.onKey = onKey
  hooks.onData = (data: string) => {
    // Guard against Ctrl+Space null bytes that can stall UTF-8 PTY streams.
    if (data && data !== '\x00') typing.raw(data)
  }
  hooks.onLink = (address: string | null) => {
    leadsTo.value = address
  }
}

/** Re-attach a parked xterm.js instance or lazily load a new one. */
async function load(ground: HTMLElement) {
  const cached = terminalCache.take(cacheKey)
  if (cached) {
    entry = cached
    terminal = cached.terminal
    fit = cached.fit
    bindHooks(cached.hooks)
    terminal.options.theme = theme.value
    terminal.options.fontSize = fontSize.value
    terminal.options.cursorBlink = !look.still
    terminal.options.screenReaderMode = forReader.value
    ground.appendChild(cached.element)
    terminal.textarea?.setAttribute('aria-label', t('terminal.label', { name: props.name }))
    terminal.focus()
    resizing = new ResizeObserver(measure)
    resizing.observe(ground)
    document.addEventListener('visibilitychange', connect)
    measure()
    return
  }

  const [{ Terminal }, { FitAddon }, { WebLinksAddon }] = await Promise.all([
    import('@xterm/xterm'),
    import('@xterm/addon-fit'),
    import('@xterm/addon-web-links'),
  ])
  if (gone) return
  const hooks: TerminalHooks = { onKey: () => true, onData: () => undefined, onLink: () => undefined }
  bindHooks(hooks)
  const wrapper = document.createElement('div')
  wrapper.className = 'tp-term-host'
  ground.appendChild(wrapper)

  terminal = new Terminal({
    theme: theme.value,
    fontFamily: getComputedStyle(ground).fontFamily,
    fontSize: fontSize.value,
    lineHeight: 1.2,
    minimumContrastRatio: 4.5,
    cursorBlink: !look.still,
    scrollback: 2000,
    screenReaderMode: forReader.value,
    linkHandler: hiddenLinks(() => terminal, (address) => hooks.onLink(address)),
  })
  fit = new FitAddon()
  terminal.loadAddon(fit)
  terminal.loadAddon(new WebLinksAddon((_event, address) => openExternal(address)))
  answerNothing(terminal)
  terminal.attachCustomKeyEventHandler((ev) => hooks.onKey(ev))
  terminal.onData((data) => hooks.onData(data))
  terminal.open(wrapper)
  terminal.textarea?.setAttribute('aria-label', t('terminal.label', { name: props.name }))
  terminal.focus()
  entry = { key: cacheKey, terminal, fit, element: wrapper, hooks }
  resizing = new ResizeObserver(measure)
  resizing.observe(ground)
  document.addEventListener('visibilitychange', connect)
}

async function start() {
  if (!terminal && box.value) {
    try {
      await load(box.value)
    } catch {
      // The part could not be fetched, for example because the server was updated meanwhile.
      emit('state', 'refused')
      return
    }
  }
  connect()
}
onMounted(start)

onBeforeUnmount(() => {
  gone = true
  clearTimeout(settled)
  document.removeEventListener('visibilitychange', connect)
  resizing?.disconnect()
  stream?.close()
  if (entry) {
    if (refused) {
      entry.element.remove()
      entry.terminal.dispose()
    } else {
      terminalCache.park(entry)
    }
    entry = undefined
  } else {
    terminal?.dispose()
  }
})

watch(forReader, (on) => terminal && (terminal.options.screenReaderMode = on))
watch(theme, (value) => terminal && (terminal.options.theme = value))
watch(fontSize, (value) => {
  if (!terminal) return
  terminal.options.fontSize = value
  measure()
})

defineExpose({
  key: (key: ScreenKey) => typing.key(key),
  /** A line written beside the terminal, sent off at once. */
  async say(text: string): Promise<boolean> {
    if (!(await mayPaste(text))) return false
    typing.text(text)
    typing.key('enter')
    return true
  },
  again: start,
  focus: () => terminal?.focus(),
})
</script>

<template>
  <!-- Keys belong to the program: Escape must not close the sheet, nor Tab leave the terminal. -->
  <div class="ground" @paste.capture="onPaste" @keydown.stop>
    <div ref="box" class="box" data-testid="terminal" />
    <p v-if="leadsTo" class="address" data-testid="terminal-address">{{ leadsTo }}</p>
  </div>
</template>

<style scoped>
.ground {
  position: relative;
  overflow: auto;
  min-height: 0;
  padding: 10px 12px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.box {
  height: 100%;
  min-height: 0;
  font-family: var(--tp-mono);
}

.box :deep(.tp-term-host) {
  height: 100%;
}

.address {
  position: absolute;
  bottom: 8px;
  left: 8px;
  max-width: calc(100% - 16px);
  padding: 4px 8px;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
  font-family: var(--tp-mono);
  font-size: 12px;
  overflow-wrap: anywhere;
  pointer-events: none;
  z-index: 20;
}

.box :deep(.xterm .xterm-viewport) {
  background: none;
}

.box :deep(.scrollbar.vertical > .slider) {
  left: 5px !important;
  width: 6px !important;
  border-radius: 999px;
}

.ground:focus-within {
  box-shadow: 0 0 0 2px var(--tp-focus);
}
</style>
