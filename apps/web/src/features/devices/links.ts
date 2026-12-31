/**
 * The link of an invitation in the form the desktop app opens; the server writes it the same way. What
 * stands behind the # of the page is the code, with `sync/` before it when it is for keeping one list.
 */
export function appLink(server: string, hash: string): string {
  const sync = hash.startsWith('sync/')
  return `thingprism://join?${new URLSearchParams({ server, code: hash.replace(/^sync\//, ''), ...(sync ? { for: 'sync' } : {}) })}`
}
/** Hand the link to the desktop app; the browser asks first. Nothing else is ever opened this way. */
export function openApp(link: string): void {
  if (link.startsWith('thingprism://')) globalThis.location.assign(link)
}
/** 「tp.example.com:8443」, as people call a server; how it is reached is said separately. */
export const hostOf = (address: string) => address.replace(/^https?:\/\//, '')
/** Whether what somebody pasted can be such a link at all; the app on this computer looks closer. */
export const looksLikeLink = (text: string) => /^(https?:\/\/\S+\/connect#\S+|thingprism:\/\/join\?\S+)$/.test(text.trim())
