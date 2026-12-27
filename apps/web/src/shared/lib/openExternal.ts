/**
 * Open a page of somebody else: in a new tab, or in the system's browser from the desktop app, whose
 * shell takes every new window there. Only web addresses, whatever the server sent.
 */
export function openExternal(url: string): void {
  if (/^https?:\/\//i.test(url)) globalThis.open(url, '_blank', 'noopener,noreferrer')
}
