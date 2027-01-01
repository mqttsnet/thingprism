import { defineComponent, onMounted, onScopeDispose, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { onLink, onLock, takeLink } from '@/shared/native/desktop'
import { toastError, toastInfo } from '@/shared/ui/toast'

import { useAccountApi } from './api'
import { readOffer } from './keyOffer'
import { useSignInFlow, type SignInRequest } from './signInFlow'

/**
 * A page in the browser offers an API key (`thingprism://add?…`). It opens the form for adding an account, filled in;
 * only 「添加」 adds it, and nothing is sent before a button is pressed. What is being filled in already is not disturbed: the offer waits until that is closed.
 */
export default defineComponent({
  setup() {
    const flow = useSignInFlow()
    const api = useAccountApi()
    const { allowed } = useWorkspace()
    let waiting: SignInRequest | null = null

    function show() {
      if (!waiting || flow.request) return
      flow.open(waiting)
      waiting = null
    }

    async function look() {
      const link = await takeLink()
      if (!link) return
      const offer = readOffer(link)
      if ('problem' in offer) return toastError(t(`accounts.offer.problem.${offer.problem}`))
      if (!allowed('accounts.manage')) return toastError(t('accounts.offer.notAllowed'))
      const { address, format, key } = offer
      const found = await attempt(api.readOffer({ address, format, api_key: key }), t('common.failed'))
      if (!found) return
      const { known, host, provider, base_url: baseUrl, options } = found.value
      if (known) return toastInfo(t('accounts.offer.known', { name: known }))
      waiting = { kind: 'add', use: 'gateway', offer: { name: offer.name, models: offer.models, key, host, provider, baseUrl: baseUrl ?? '', options } }
      show()
    }

    onMounted(() => void look())
    onScopeDispose(onLink(() => void look()))
    onScopeDispose(onLock((locked) => void (locked || look())))
    watch(() => flow.request, show)
    return () => null
  },
})
