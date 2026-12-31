import { computed, ref, shallowRef } from 'vue'

import { ApiError, errorText } from '@/shared/api/client'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'

import { useTransferApi, type AccountCheck, type IfHere, type Imported, type LockedFile, type Preview } from './api'
import { firstChoice, toBase64, wanted, type Choice } from './state'

export type ImportStep = 'file' | 'accounts' | 'check' | 'done'
const PASSWORD_WRONG = 'bundle_password_wrong'

/**
 * Where somebody is between choosing a file and having the accounts. The file and its password stay on
 * this page for as long as the dialog is open; the server gets them again with every question.
 */
export function useImport() {
  const api = useTransferApi()

  const step = ref<ImportStep>('file')
  const fileName = ref('')
  const password = ref('')
  const fileError = ref<string | null>(null)
  const passwordError = ref<string | null>(null)
  const busy = ref(false)

  const preview = shallowRef<Preview | null>(null)
  const choice = shallowRef<Choice>({ chosen: new Set(), ifHere: {} })
  /** `own`, or a proxy of this workspace for all accounts. */
  const proxy = ref('own')
  const checks = shallowRef<AccountCheck[] | null>(null)
  const result = shallowRef<Imported | null>(null)

  let content = ''
  let round = 0
  const locked = (): LockedFile => ({ file: content, password: password.value })
  const bringing = computed(() => wanted(preview.value?.accounts ?? [], choice.value))

  function reset() {
    round++
    content = ''
    step.value = 'file'
    fileName.value = password.value = ''
    fileError.value = passwordError.value = null
    preview.value = checks.value = result.value = null
    proxy.value = 'own'
    busy.value = false
  }

  async function take(file: File) {
    fileError.value = passwordError.value = null
    try {
      content = toBase64(new Uint8Array(await file.arrayBuffer()))
      fileName.value = file.name
    } catch {
      fileError.value = t('transfer.import.notReadable')
    }
  }

  /** What is wrong with the password belongs under the password; everything else is about the file. */
  async function open() {
    busy.value = true
    passwordError.value = fileError.value = null
    try {
      const found = await api.preview(locked())
      preview.value = found
      choice.value = firstChoice(found.accounts)
      step.value = 'accounts'
    } catch (error) {
      const text = errorText(error, t('common.failed'))
      if (error instanceof ApiError && error.code === PASSWORD_WRONG) passwordError.value = text
      else fileError.value = text
    }
    busy.value = false
  }

  function toggle(key: string) {
    const chosen = new Set(choice.value.chosen)
    if (!chosen.delete(key)) chosen.add(key)
    choice.value = { ...choice.value, chosen }
  }
  function decide(key: string, ifHere: IfHere) {
    choice.value = { ...choice.value, ifHere: { ...choice.value.ifHere, [key]: ifHere } }
  }
  function decideAll(ifHere: IfHere) {
    const next: Record<string, IfHere> = { ...choice.value.ifHere }
    for (const account of preview.value?.accounts ?? []) {
      if (account.here && !account.problem) next[account.key] = ifHere
    }
    choice.value = { ...choice.value, ifHere: next }
  }

  /** Only the answer to the latest question counts: another proxy may be chosen while one is asked. */
  async function check() {
    const mine = ++round
    step.value = 'check'
    checks.value = null
    busy.value = true
    const answer = await attempt(
      api.check({ ...locked(), accounts: bringing.value.map((a) => a.key), proxy: proxy.value }),
      t('transfer.check.failed'),
    )
    if (mine !== round) return
    checks.value = answer?.value ?? null
    busy.value = false
  }

  function useProxy(id: string) {
    proxy.value = id
    void check()
  }

  async function run() {
    round++
    busy.value = true
    const answer = await attempt(api.importFile({ ...locked(), accounts: bringing.value, proxy: proxy.value }), t('common.failed'))
    busy.value = false
    if (!answer) return
    result.value = answer.value
    step.value = 'done'
  }

  function back() {
    round++
    busy.value = false
    step.value = 'accounts'
  }

  return {
    step, fileName, password, fileError, passwordError, busy, preview, choice, proxy, checks, result, bringing,
    reset, take, open, toggle, decide, decideAll, check, useProxy, run, back,
  }
}
