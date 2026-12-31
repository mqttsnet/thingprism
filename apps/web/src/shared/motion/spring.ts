/**
 * A spring for what is in somebody's hand: it starts from where things are and with the speed they have, and can be
 * sent elsewhere at any moment without a jolt. What only opens or changes places uses `--tp-spring` in CSS instead.
 */
export interface SpringForce {
  /** 1 comes to rest without swinging; a little less for what was thrown. */
  damping?: number
  /** About how long it takes to get there, in seconds. */
  response?: number
}

type Numbers<K extends string> = Record<K, number>

export interface Spring<K extends string> {
  readonly now: Readonly<Numbers<K>>
  /** Go there. The speed is the one it has, or that of the hand (px/s). `rest` is called when it has arrived. */
  to: (target: Partial<Numbers<K>>, how?: SpringForce & { speed?: Partial<Numbers<K>>; rest?: () => void }) => void
  /** Be there, at rest. */
  set: (values: Partial<Numbers<K>>) => void
  stop: () => void
}

const NEAR = 0.3
const SLOW = 6
const LONGEST_FRAME = 0.032
/** Four small steps a frame keep a stiff spring from swinging up. */
const STEPS = 4

export function createSpring<K extends string>(start: Numbers<K>, show: (now: Readonly<Numbers<K>>) => void, still: () => boolean = () => false): Spring<K> {
  const now = { ...start }
  const keys = Object.keys(start) as K[]
  const speed = Object.fromEntries(keys.map((key) => [key, 0])) as Numbers<K>
  const target = { ...start }
  let frame = 0
  let rest: (() => void) | undefined

  function arrive() {
    Object.assign(now, target)
    for (const key of keys) speed[key] = 0
    show(now)
    const done = rest
    rest = undefined
    done?.()
  }

  return {
    now,
    to(next, { damping = 1, response = 0.4, speed: given, rest: done } = {}) {
      cancelAnimationFrame(frame)
      Object.assign(target, next)
      Object.assign(speed, given)
      rest = done
      if (still()) return arrive()
      const stiffness = ((2 * Math.PI) / response) ** 2
      const drag = (4 * Math.PI * damping) / response
      let last: number | undefined
      const step = (time: number) => {
        const passed = Math.min(LONGEST_FRAME, (time - (last ?? time - 1000 / 60)) / 1000) / STEPS
        last = time
        for (let i = 0; i < STEPS; i++)
          for (const key of keys) {
            speed[key] += (-stiffness * (now[key] - target[key]) - drag * speed[key]) * passed
            now[key] += speed[key] * passed
          }
        if (keys.every((key) => Math.abs(now[key] - target[key]) <= NEAR && Math.abs(speed[key]) <= SLOW)) return arrive()
        show(now)
        frame = requestAnimationFrame(step)
      }
      frame = requestAnimationFrame(step)
    },
    set(values) {
      cancelAnimationFrame(frame)
      rest = undefined
      Object.assign(now, values)
      Object.assign(target, now)
      for (const key of keys) speed[key] = 0
      show(now)
    },
    stop() {
      cancelAnimationFrame(frame)
      rest = undefined
    },
  }
}

/** Where a pointer was in its last moments, for the speed it lets go with. */
export function followPointer() {
  let samples: { at: number; x: number; y: number }[] = []
  return {
    add: (event: Pick<PointerEvent, 'timeStamp' | 'clientX' | 'clientY'>) => {
      samples = [...samples.filter((s) => event.timeStamp - s.at < 100), { at: event.timeStamp, x: event.clientX, y: event.clientY }]
    },
    /** One axis, for `releaseVelocity`. */
    samples: (axis: 'x' | 'y') => samples.map((s) => ({ at: s.at, position: s[axis] })),
  }
}
