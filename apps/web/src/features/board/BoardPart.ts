import { defineAsyncComponent, defineComponent, h, shallowRef } from 'vue'

import { usePhone } from '@/app/phone/platform'
import { board as shell, type BoardAbilities } from '@/shared/native/board'

import { useBoard } from './store'

/** The board belongs to the frame: on the desktop where the app can show it there, else on our own page. */
const BoardFeed = defineAsyncComponent(() => import('./BoardFeed'))
const BoardHere = defineAsyncComponent(() => import('./components/BoardHere.vue'))

export default defineComponent({
  props: { workspaceId: { type: String, required: true } },
  setup(props) {
    const board = useBoard()
    const phone = usePhone()
    /** Undefined until the app has answered. */
    const abilities = shallowRef<BoardAbilities | null>()
    void shell.read().then((answer) => (abilities.value = answer))
    return () => {
      const app = abilities.value
      if (app === undefined) return null
      // An app that has no board of its own (some Linux desktops) may still have the rest.
      const here = !app?.board && board.look.on && !phone.value
      return [app && h(BoardFeed, { workspaceId: props.workspaceId, abilities: app }), here ? h(BoardHere) : null]
    }
  },
})
