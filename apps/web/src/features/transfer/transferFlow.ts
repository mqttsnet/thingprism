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
  /** A move to go on with: fetch the file again, say that it works over there, or take it back. */
  const moving = shallowRef<string | null>(null)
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
  const openMove = (id: string) => void (moving.value = id)
  const closeMove = () => void (moving.value = null)

  return { exporting, importing, moving, openExport, exported, closeExport, openImport, closeImport, openMove, closeMove }
})
