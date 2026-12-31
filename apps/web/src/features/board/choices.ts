import { AUTO, BOARD_DRAWS, BOARD_KINDS, MOST_ITEMS, type BoardGlance, type BoardItem, type BoardKind, type BoardLook, type BoardSize } from './content'

/** What somebody chose about the board and the tray icon (设置 → 悬浮看板). It is kept on this computer, not on the server. */
export interface Choices {
  /** Without `still`, which is chosen for the whole app (设置 → 外观). */
  look: Omit<BoardLook, 'still'>
  glance: Pick<BoardGlance, 'hover' | 'beside'>
}

/** Goes up when the meaning of a value changes; new ones need no new version. */
const VERSION = 1

export const newItem = (id: string, kind: BoardKind, size: BoardSize = BOARD_KINDS[kind][0]): BoardItem => ({ id, kind, size, of: AUTO, draw: 'ring' })

export const DEFAULTS: Choices = {
  look: {
    on: false,
    shape: 'board',
    columns: 2,
    size: 100,
    clear: 55,
    colour: 'auto',
    top: true,
    hide_in_full_screen: true,
    click_through: false,
    items: [newItem('1', 'quota', 'm'), newItem('2', 'tokens'), newItem('3', 'work'), newItem('4', 'many')],
  },
  glance: { hover: true, beside: 'percent' },
}

/** The ends of the sliders, and how far one step goes. */
export const RANGES = { size: { min: 70, max: 130, step: 5 }, clear: { min: 0, max: 90, step: 5 } } as const

type Saved = Record<string, unknown>
const isRecord = (value: unknown): value is Saved => !!value && typeof value === 'object' && !Array.isArray(value)

const oneOf = <T>(options: readonly T[], value: unknown, otherwise: T): T => (options.includes(value as T) ? (value as T) : otherwise)
const flag = (value: unknown, otherwise: boolean) => (typeof value === 'boolean' ? value : otherwise)
const within = ({ min, max }: { min: number; max: number }, value: unknown, otherwise: number) =>
  typeof value === 'number' && Number.isFinite(value) ? Math.min(max, Math.max(min, Math.round(value))) : otherwise

function readItems(value: unknown): BoardItem[] | null {
  if (!Array.isArray(value)) return null
  const seen = new Set<string>()
  return value
    .flatMap((item): BoardItem[] => {
      if (!isRecord(item) || typeof item.id !== 'string' || seen.has(item.id) || !Object.hasOwn(BOARD_KINDS, String(item.kind))) return []
      seen.add(item.id)
      const kind = item.kind as BoardKind
      return [{ id: item.id, kind, size: oneOf<BoardSize>(BOARD_KINDS[kind], item.size, BOARD_KINDS[kind][0]), of: typeof item.of === 'string' ? item.of : AUTO, draw: oneOf(BOARD_DRAWS, item.draw, 'ring') }]
    })
    .slice(0, MOST_ITEMS)
}

/** What was saved; whatever is missing or not known is as it came. Null: nothing was saved. */
export function readChoices(saved: string): Choices | null {
  let record: unknown
  try {
    record = JSON.parse(saved)
  } catch {
    return null
  }
  if (!isRecord(record) || record.v !== VERSION) return null
  const [look, glance] = [isRecord(record.look) ? record.look : {}, isRecord(record.glance) ? record.glance : {}]
  const d = DEFAULTS.look
  return {
    look: {
      on: flag(look.on, d.on),
      shape: oneOf(['board', 'pill'] as const, look.shape, d.shape),
      columns: oneOf([1, 2, 3, 4] as const, look.columns, d.columns),
      size: within(RANGES.size, look.size, d.size),
      clear: within(RANGES.clear, look.clear, d.clear),
      colour: oneOf(['auto', 'light', 'dark'] as const, look.colour, d.colour),
      top: flag(look.top, d.top),
      hide_in_full_screen: flag(look.hide_in_full_screen, d.hide_in_full_screen),
      click_through: flag(look.click_through, d.click_through),
      items: readItems(look.items) ?? d.items,
    },
    glance: { hover: flag(glance.hover, DEFAULTS.glance.hover), beside: oneOf(['none', 'percent', 'ring'] as const, glance.beside, DEFAULTS.glance.beside) },
  }
}

export const writeChoices = (choices: Choices): string => JSON.stringify({ v: VERSION, ...choices })

/** An ID no card of these has. */
export const nextId = (items: readonly BoardItem[]): string => String(Math.max(0, ...items.map((item) => Number(item.id) || 0)) + 1)
