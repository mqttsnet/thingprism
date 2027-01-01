import { computed, ref, shallowRef, watch } from 'vue'

import { usePreferences } from '@/app/preferences'

import { useAccounts, type Account } from './api'
import { nextColor } from './colors'
import { useSignInFlow, type OfferedKey } from './signInFlow'
import { emptyForm, methodOf, missing, signInBody, signInOrder, type SignInForm } from './signInForm'
import { useSignInRun } from './useSignInRun'
import { useVendors, vendorName, type Provider, type Use, type VendorInfo } from './vendors'

export type SignInStep = 'vendor' | 'form' | 'wait' | 'link' | 'code' | 'failed' | 'done'

/**
 * Where somebody is between 「添加账号」 and 「添加好了」. A new account used for work and for chat
 * signs in twice; the second login joins the account the first one made.
 */
export function useSignInSteps() {
  const flow = useSignInFlow()
  const accounts = useAccounts()
  const preferences = usePreferences()
  const { vendors, vendorById, providerById } = useVendors()

  const remembered = () => ({ place: preferences.signInPlace, browser: preferences.signInBrowser })

  const vendor = shallowRef<VendorInfo>()
  const form = ref<SignInForm>(emptyForm(undefined, undefined, remembered()))
  const keyVendor = ref('')
  /** The seat this sign-in is for. */
  const seatId = ref<string>()
  /** The logins still to do. */
  const queue = ref<Use[]>([])
  /** The account the first of two sign-ins made. */
  const madeId = ref<string | null>(null)

  const existing = computed(() => (flow.request?.kind === 'login' ? flow.request.account : null))
  const account = computed<Account | null>(() => existing.value ?? (madeId.value ? (accounts.byId.value.get(madeId.value) ?? null) : null))
  const use = computed<Use | undefined>(() => queue.value[0])
  const provider = computed<Provider | undefined>(() => use.value && vendor.value?.[use.value])
  /** Whether the account was signed in to this before. */
  const renewing = ref(false)

  const run = useSignInRun((done) => {
    const id = existing.value?.id ?? madeId.value ?? done.account_id
    if (!existing.value) madeId.value = id
    queue.value = queue.value.slice(1)
    if (!queue.value.length) flow.finish(id)
  })

  function chooseVendor(next: VendorInfo) {
    vendor.value = next
    form.value = emptyForm(next, flow.request?.kind === 'add' ? flow.request.use : undefined, remembered())
    queue.value = signInOrder(form.value.uses)
  }

  const keyVendors = computed(() => vendors.value.filter((v) => v.gateway).map((v) => ({ value: v.id, label: vendorName(v) })))
  /** `vendorId`: whose key, where that was said already. */
  function chooseKey(vendorId?: string) {
    keyVendor.value = vendorId ?? (keyVendor.value || (keyVendors.value[0]?.value ?? ''))
    vendor.value = vendorById.value.get(keyVendor.value)
    form.value = emptyForm(undefined, undefined, remembered())
    queue.value = ['gateway']
    form.value.baseUrl = vendor.value?.gateway?.default_base_url ?? ''
  }

  function fillIn(offer: OfferedKey) {
    vendor.value = vendorById.value.get(providerById.value.get(offer.provider)?.vendor_id ?? '')
    keyVendor.value = vendor.value?.id ?? ''
    Object.assign(form.value, { name: offer.name, apiKey: offer.key, baseUrl: offer.baseUrl, options: offer.options, models: offer.models })
    queue.value = ['gateway']
  }
  const offer = computed(() => (flow.request?.kind === 'add' ? flow.request.offer : undefined))

  watch(
    () => flow.request,
    (request) => {
      run.stop()
      form.value = emptyForm(undefined, undefined, remembered())
      vendor.value = undefined
      queue.value = []
      madeId.value = null
      renewing.value = false
      seatId.value = undefined
      if (request?.kind === 'seat') {
        const tool = providerById.value.get(request.providerId)
        vendor.value = tool && vendorById.value.get(tool.vendor_id)
        form.value.name = request.name
        seatId.value = request.seatId
        queue.value = ['work']
      } else if (request?.kind === 'login') {
        vendor.value = vendorById.value.get(request.account.vendor_id)
        queue.value = [request.use]
        renewing.value = request.account.logins.some((l) => l.use === request.use)
      } else if (request?.kind === 'add' && request.offer) fillIn(request.offer)
      else if (request?.use === 'gateway') chooseKey()
      else if (request?.vendorId) {
        const wanted = vendorById.value.get(request.vendorId)
        if (wanted) chooseVendor(wanted)
      }
    },
  )
  // What a new account is for can change until the first sign-in starts.
  watch(
    () => form.value.uses,
    (uses) => {
      if (!account.value && !seatId.value && (uses.work || uses.chat)) queue.value = signInOrder(uses)
    },
  )
  watch(keyVendor, (id) => {
    if (use.value === 'gateway' && !existing.value && vendor.value?.id !== id) {
      vendor.value = vendorById.value.get(id)
      form.value.baseUrl = vendor.value?.gateway?.default_base_url ?? ''
      form.value.options = {}
    }
  })

  const step = computed<SignInStep>(() => {
    // The pasted text is being checked: the page stays, it may have to be pasted again.
    if (run.current.value?.method === 'link' && run.current.value.state === 'checking') return 'link'
    switch (run.current.value?.state) {
      case undefined:
        return provider.value ? 'form' : 'vendor'
      case 'done':
        return 'done'
      case 'failed':
      case 'cancelled':
        return 'failed'
      case 'waiting_paste':
        return 'link'
      case 'waiting_code':
        return 'code'
      default:
        return 'wait'
    }
  })

  const ready = computed(() => !!provider.value && !missing(form.value, provider.value))
  const choice = computed(() => (provider.value?.login_methods.length ?? 0) > 1)

  /** The colour as the form shows it: the one that was chosen, or the next free one. */
  const color = computed({
    get: () => form.value.color || nextColor(accounts.data.value ?? []),
    set: (value) => (form.value.color = value),
  })

  function start() {
    if (!provider.value || !ready.value) return
    // The one that was seen, even if the list has changed meanwhile.
    form.value.color = color.value
    void run.start(signInBody(form.value, provider.value, account.value, seatId.value))
  }

  /** The same again, with a link that can be opened in any browser. */
  function byLink() {
    run.stop()
    form.value.method = 'link'
    start()
  }

  /** The same key again, with the names of its models: then no list is needed. */
  function withModels(names: string[]) {
    run.stop()
    form.value.models = names
    start()
  }

  /** The second of two logins: at once where there is one way to do it, else with its own form. */
  function next() {
    run.stop()
    form.value.method = ''
    if (!choice.value) start()
  }

  /** Keep the same vendor, proxy and pool to add another account back-to-back without reopening the sheet. */
  function addAnother() {
    const keep = {
      uses: { ...form.value.uses },
      proxyId: form.value.proxyId,
      poolId: form.value.poolId,
      deviceId: form.value.deviceId,
      baseUrl: form.value.baseUrl,
      options: { ...form.value.options },
      wasGateway: use.value === 'gateway' || (vendor.value?.gateway && !vendor.value.work && !vendor.value.chat),
    }
    run.stop()
    madeId.value = null
    renewing.value = false
    form.value = {
      ...emptyForm(vendor.value, undefined, remembered()),
      uses: keep.uses,
      proxyId: keep.proxyId,
      poolId: keep.poolId,
      deviceId: keep.deviceId,
      baseUrl: keep.baseUrl,
      options: keep.options,
    }
    queue.value = keep.wasGateway ? ['gateway'] : signInOrder(form.value.uses)
  }

  return {
    step,
    vendor,
    provider,
    account,
    use,
    form,
    color,
    keyVendor,
    keyVendors,
    renewing,
    seatId,
    offer,
    ready,
    choice,
    run,
    method: computed(() => (provider.value ? methodOf(form.value, provider.value) : 'browser')),
    chooseVendor,
    chooseKey,
    start,
    withModels,
    next,
    byLink,
    addAnother,
  }
}
