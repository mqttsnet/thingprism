import { defineStore } from 'pinia'
import { ref } from 'vue'

/**
 * Connecting a computer can start on the page of computers and where an account needs one. The sheet is
 * mounted once in the frame (./shell.ts).
 */
export const useConnectFlow = defineStore('connect-flow', () => {
  const open = ref(false)
  return { open, start: () => (open.value = true) }
})
