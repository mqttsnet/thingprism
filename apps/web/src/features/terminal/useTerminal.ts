import { defineStore } from 'pinia'
import { ref } from 'vue'

/** The window whose screen is open. Any page opens it with one line; it is mounted once (./shell.ts). */
export const useTerminal = defineStore('terminal', () => {
  const windowId = ref<string | null>(null)
  const open = (window: { id: string }) => void (windowId.value = window.id)
  const close = () => void (windowId.value = null)
  return { windowId, open, close }
})
