import { defineComponent, onScopeDispose } from 'vue'
import { useRouter } from 'vue-router'

import { onOpenPage } from '@/shared/native/desktop'

/** A `thingprism://` link opens its page without reloading, so nothing that is open here gets lost. */
export default defineComponent({
  setup() {
    const router = useRouter()
    onScopeDispose(onOpenPage((path) => void router.push(path)))
    return () => null
  },
})
