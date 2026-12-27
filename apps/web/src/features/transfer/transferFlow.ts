import { defineStore } from 'pinia'
import { shallowRef } from 'vue'

/**
 * Exporting starts at one account or at several selected ones, importing on the list of accounts. The
 * dialogs are mounted once in the frame (./shell.ts); any page opens them with one line.
 */
export const useTransferFlow = defineStore('transfer-flow', () => {
  /** Accounts to export, by the id of the account or of one of its logins; null: nothing is exported. */
  const exporting = shallowRef<readonly string[] | null>(null)
  const importing = shallowRef(false)
  let onDone: (() => void) | undefined

  /** `done` runs once the file is written: a selection has then done its work. */
  function openExport(ids: readonly string[], done?: () => void) {
    onDone = done
    exporting.value = ids
  }

  function exported() {
    onDone?.()
    closeExport()
  }

  function closeExport() {
    onDone = undefined
    exporting.value = null
  }

  const openImport = () => void (importing.value = true)
  const closeImport = () => void (importing.value = false)

  return { exporting, importing, openExport, exported, closeExport, openImport, closeImport }
})
