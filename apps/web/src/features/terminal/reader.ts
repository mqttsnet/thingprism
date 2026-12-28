import { ref, watch } from 'vue'

const KEY = 'tp.terminal.reader'

function read(): boolean {
  try {
    return globalThis.localStorage?.getItem(KEY) === 'on'
  } catch {
    return false
  }
}

/**
 * Whether the terminal says for a screen reader what it shows. Not always on: a page cannot tell whether
 * somebody uses one, and xterm.js then takes no emoji from the system's picker. Remembered on this device.
 */
export const forReader = ref(read())

watch(forReader, (on) => {
  try {
    if (on) globalThis.localStorage?.setItem(KEY, 'on')
    else globalThis.localStorage?.removeItem(KEY)
  } catch {
    // Blocked storage: the choice lasts until the page is closed.
  }
})
