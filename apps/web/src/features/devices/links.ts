/** The link of an invitation in the form the desktop app opens; the server writes it the same way. */
export const appLink = (server: string, code: string) => `thingprism://join?${new URLSearchParams({ server, code })}`
/** Hand the link to the desktop app; the browser asks first. Nothing else is ever opened this way. */
export function openApp(link: string): void {
  if (link.startsWith('thingprism://')) globalThis.location.assign(link)
}
/** 「tp.example.com:8443」, as people call a server; how it is reached is said separately. */
export const hostOf = (address: string) => address.replace(/^https?:\/\//, '')
/** Whether what somebody pasted can be such a link at all; the app on this computer looks closer. */
export const looksLikeLink = (text: string) => /^(https?:\/\/\S+\/connect#\S+|thingprism:\/\/join\?\S+)$/.test(text.trim())
