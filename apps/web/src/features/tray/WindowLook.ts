import { defineComponent, onScopeDispose, watch } from 'vue'

import { useLook } from '@/app/look'
import { inDesktopApp, onSize, showLook } from '@/shared/native/desktop'

/** The app's window goes along with the looks of the page: its title bar, and the size chosen in the menu. */
export default defineComponent({
  setup() {
    const look = useLook()
    if (inDesktopApp()) {
      const chosen = () => (look.look.theme === 'auto' ? null : look.look.theme === 'dark')
      // An older app does not know the command; the page itself is right all the same.
      watch(chosen, (dark) => void showLook(dark).catch(() => undefined), { immediate: true })
      onScopeDispose(onSize(look.resize))
    }
    return () => null
  },
})
