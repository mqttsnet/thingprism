import { defineStore } from 'pinia'
import { computed, shallowRef } from 'vue'

import { usePreferences } from '@/app/preferences'

import { DEFAULTS, newItem, nextId, readChoices, writeChoices, type Choices } from './choices'
import { MOST_ITEMS, type BoardItem, type BoardKind, type BoardSize } from './content'
import { takeOverFloatingPanel } from './floatingPanel'

/** The board as somebody set it up. Every change shows at once and is kept on this computer. */
export const useBoard = defineStore('board', () => {
  const preferences = usePreferences()
  const saved = readChoices(preferences.board)
  const choices = shallowRef<Choices>(saved ?? DEFAULTS)

  function keep(next: Choices) {
    choices.value = next
    preferences.board = writeChoices(next)
  }

  const before = takeOverFloatingPanel()
  if (before && !saved) {
    keep(before.choices)
    preferences.boardPlace = JSON.stringify(before.place)
  }

  const look = computed(() => choices.value.look)
  const glance = computed(() => choices.value.glance)
  const items = computed(() => look.value.items)

  function set<K extends keyof Choices['look']>(key: K, value: Choices['look'][K]) {
    keep({ ...choices.value, look: { ...look.value, [key]: value } })
  }
  function setGlance<K extends keyof Choices['glance']>(key: K, value: Choices['glance'][K]) {
    keep({ ...choices.value, glance: { ...glance.value, [key]: value } })
  }

  /** At the end; answers its ID, or null when there is no room for another. */
  function add(kind: BoardKind, size?: BoardSize): string | null {
    if (items.value.length >= MOST_ITEMS) return null
    const item = newItem(nextId(items.value), kind, size)
    set('items', [...items.value, item])
    return item.id
  }

  /** Answers how to put it back. */
  function remove(id: string): () => void {
    const before = items.value
    set('items', before.filter((item) => item.id !== id))
    return () => set('items', before)
  }

  const change = (id: string, to: Partial<Omit<BoardItem, 'id' | 'kind'>>) => set('items', items.value.map((item) => (item.id === id ? { ...item, ...to } : item)))

  /** Another place in the list, counted from 0. */
  function move(id: string, to: number) {
    const own = items.value.find((item) => item.id === id)
    if (!own) return
    const rest = items.value.filter((item) => item !== own)
    set('items', [...rest.slice(0, to), own, ...rest.slice(to)])
  }

  return { look, glance, items, set, setGlance, add, remove, change, move }
})
