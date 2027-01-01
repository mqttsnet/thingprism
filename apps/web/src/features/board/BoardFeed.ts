import { defineComponent, onScopeDispose, watch, type PropType } from 'vue'

import { useLook } from '@/app/look'
import { useNow } from '@/shared/lib/useNow'
import { board as shell, type BoardAbilities } from '@/shared/native/board'

import { readable, type BoardContent } from './content'
import { glanceOf } from './glance'
import { useBoard } from './store'
import { useBoardDeeds } from './useBoardDeeds'
import { useBoardFacts } from './useBoardFacts'

/** Several things change together, and a drag of a slider many times a second. */
const TOGETHER_MS = 120
/** The widgets of the system call their figures old when they have heard nothing for 45 minutes. */
const STILL_SO_MS = 10 * 60_000

/**
 * Fills the board, the glance and the system's widgets of the desktop app as long as somebody is signed in, and does
 * what is chosen on them. The window may be hidden meanwhile.
 */
export default defineComponent({
  props: { workspaceId: { type: String, required: true }, abilities: { type: Object as PropType<BoardAbilities>, required: true } },
  setup(props) {
    const board = useBoard()
    const look = useLook()
    const now = useNow(60_000)
    const wanted = () => {
      const { widgets, glance, beside } = props.abilities
      return board.look.on || widgets || (glance && board.glance.hover) || (beside && board.glance.beside !== 'none')
    }
    const facts = useBoardFacts({ look: () => board.look, wanted })

    let filled = false
    function fill() {
      const content = facts.value && readable({ ...facts.value, at: new Date().toISOString() } as BoardContent)
      // Until they are here for the first time, what the app still shows is not taken away.
      if (!content && !filled) return
      filled = true
      const glance = content ? glanceOf(content, board.glance, now.value) : { ...board.glance, percent: null, low: false, tooltip: 'ThingPrism' }
      void shell.fill({ content: content ? JSON.stringify(content) : '', look: { ...board.look, still: look.still }, glance }).catch(() => undefined)
    }

    let timer: ReturnType<typeof setTimeout> | undefined
    watch(
      () => JSON.stringify([facts.value, board.look, board.glance, look.still, facts.value && glanceOf(facts.value as BoardContent, board.glance, now.value)]),
      () => {
        timer ??= setTimeout(() => {
          timer = undefined
          fill()
        }, TOGETHER_MS)
      },
      { immediate: true },
    )
    const stillSo = setInterval(() => facts.value && fill(), STILL_SO_MS)
    // Another workspace is somebody else's business: nothing of the last one stays.
    watch(() => props.workspaceId, () => void shell.fill({ content: '', look: board.look, glance: board.glance }).catch(() => undefined))

    onScopeDispose(shell.onDeed(useBoardDeeds()))
    onScopeDispose(() => {
      clearTimeout(timer)
      clearInterval(stillSo)
      void shell.fill({ content: '', look: board.look, glance: board.glance }).catch(() => undefined)
    })
    return () => null
  },
})
