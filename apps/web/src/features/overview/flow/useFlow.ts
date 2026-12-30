import { onBeforeUnmount, onMounted, watch, type Ref } from 'vue'

import { FlowEngine, type FlowSource, type FlowTarget } from './engine'
import { stageOf } from './geometry'
import { paint } from './paint'

/**
 * Runs the picture between the two lists: measures where their rows are (`[data-flow]`, by key), moves
 * the light and draws it. A frame is drawn only while something moves; then it stands still and costs
 * nothing.
 */
/** Sleep between two frames, so that a screen of 120 or 165 Hz does not make the page work for each one. */
const REST_MS = 11
/** Half as many frames are enough for the light of windows at work, which goes on for hours. */
const CALM_REST_MS = 28
/** Room at the right for the soft light around the last point. */
const MARGIN = 12
/** At most this much time passes in one step, so nothing jumps after a pause. */
const LONGEST_STEP = 0.05
const SHARPEST = 2

export interface FlowView {
  sources: readonly FlowSource[]
  targets: readonly FlowTarget[]
  dark: boolean
  still: boolean
  /** Grey for what belongs to nobody. */
  base: string
  highlight: string | null
}

export function useFlow(
  root: Readonly<Ref<HTMLElement | null>>,
  canvas: Readonly<Ref<HTMLCanvasElement | null>>,
  view: Readonly<Ref<FlowView>>,
  glow?: Readonly<Ref<HTMLElement | null>>,
) {
  const engine = new FlowEngine()
  const widths = new Map<string, number>()
  const gradients = new Map<string, CanvasGradient>()
  let context: CanvasRenderingContext2D | null = null
  let ratio = 1
  let frame = 0
  let alarm: ReturnType<typeof setTimeout> | undefined
  let resting: ReturnType<typeof setTimeout> | undefined
  let last = 0
  let watcher: ResizeObserver | undefined

  function syncGlow() {
    if (glow?.value) glow.value.style.opacity = String(engine.glowOpacity)
  }

  function wake() {
    if (resting) return
    clearTimeout(alarm)
    if (!frame && context && engine.stage && !document.hidden) frame = requestAnimationFrame(draw)
  }

  function rest() {
    resting = setTimeout(() => {
      resting = undefined
      wake()
    }, engine.calm ? CALM_REST_MS : REST_MS)
  }

  function draw(now: number) {
    frame = 0
    if (!context || !engine.stage) return
    const seconds = Math.min(LONGEST_STEP, (now - last) / 1000)
    last = now
    const moving = engine.step(now, seconds)
    const easing = paint(context, ratio, engine, { ...view.value, widths, gradients }, now)
    syncGlow()
    if (moving || easing) return rest()
    const next = engine.nextWake(now)
    if (next !== null) alarm = setTimeout(wake, next - now)
  }

  /** Where everything is now. Below a certain width there is no picture, only the lists. */
  function measure() {
    const element = canvas.value
    const box = element?.parentElement?.getBoundingClientRect()
    if (!element || !box?.width || !box.height || !root.value) {
      engine.stage = null
      return
    }
    ratio = Math.min(SHARPEST, globalThis.devicePixelRatio || 1)
    const [width, height] = [Math.round(box.width) + MARGIN, Math.round(box.height)]
    const resized = element.width !== width * ratio || element.height !== height * ratio
    if (resized) {
      element.width = width * ratio
      element.height = height * ratio
    }
    const places = new Map<string, number>()
    for (const row of root.value.querySelectorAll<HTMLElement>('[data-flow]')) {
      const at = row.getBoundingClientRect()
      places.set(row.dataset.flow!, at.top + at.height / 2 - box.top)
    }
    const at = (keys: readonly string[]) => new Map(keys.flatMap((key) => (places.has(key) ? [[key, places.get(key)!] as const] : [])))
    engine.layout(stageOf(width - MARGIN, height), at(view.value.sources.map((s) => s.id)), at(view.value.targets.map((t) => t.key)))
    root.value.style.setProperty('--prism-scale', String(engine.stage!.scale))
    // A canvas of a new size is empty: not even for one frame.
    if (resized && context) {
      paint(context, ratio, engine, { ...view.value, widths, gradients }, performance.now())
      syncGlow()
    }
  }

  function pulse() {
    engine.pulse(performance.now())
    syncGlow()
    wake()
  }

  function show() {
    const { sources, targets, still } = view.value
    engine.still = still
    engine.show(sources, targets, performance.now())
    measure()
    syncGlow()
    wake()
  }

  const onVisible = () => {
    last = performance.now()
    wake()
  }

  onMounted(() => {
    context = canvas.value?.getContext('2d') ?? null
    show()
    watcher = globalThis.ResizeObserver && new ResizeObserver(() => (measure(), wake()))
    if (root.value) watcher?.observe(root.value)
    document.addEventListener('visibilitychange', onVisible)
  })
  // After the rows are on the page: their places are measured.
  watch(view, show, { flush: 'post' })
  onBeforeUnmount(() => {
    cancelAnimationFrame(frame)
    clearTimeout(alarm)
    clearTimeout(resting)
    watcher?.disconnect()
    document.removeEventListener('visibilitychange', onVisible)
    context = null
  })

  return { engine, wake, pulse }
}
