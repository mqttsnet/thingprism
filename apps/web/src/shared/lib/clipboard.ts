/**
 * Copy text to the clipboard. Returns whether it worked.
 *
 * `navigator.clipboard` exists only in secure contexts (HTTPS or localhost). A self-hosted server
 * opened at a plain-HTTP LAN address (http://192.168.1.5:8736) has none, so fall back to selecting
 * a hidden text area and `execCommand('copy')`, which browsers still honour inside a click.
 */
export async function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // Permission denied or not focused: try the old way.
    }
  }
  return copyWithSelection(text)
}

function copyWithSelection(text: string): boolean {
  const focused = document.activeElement instanceof HTMLElement ? document.activeElement : null
  // Inside a modal the text area has to sit in the dialog, or its focus trap takes focus back.
  const host = focused?.closest<HTMLElement>('[role="dialog"], .n-modal, .n-drawer') ?? document.body
  const area = document.createElement('textarea')
  area.value = text
  area.setAttribute('readonly', '')
  area.setAttribute('aria-hidden', 'true')
  Object.assign(area.style, { position: 'fixed', top: '0', left: '0', width: '1px', height: '1px', opacity: '0' })
  host.append(area)
  area.focus({ preventScroll: true })
  area.select()
  area.setSelectionRange(0, text.length) // iOS ignores select()
  const copied = execCopy()
  area.remove()
  focused?.focus({ preventScroll: true })
  return copied
}

function execCopy(): boolean {
  try {
    return typeof document.execCommand === 'function' && document.execCommand('copy')
  } catch {
    return false
  }
}
