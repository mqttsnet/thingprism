/** A link of sync, as the system hands it to the app or somebody pastes it. */
export const isSyncLink = (text: string) => /^thingprism:\/\/join\?\S*\bfor=sync\b/.test(text.trim()) || /^https?:\/\/\S+\/connect#sync\/\S+$/.test(text.trim())

/**
 * The page of a server where somebody signs in and gets a link, from its address as people type it:
 * 「sync.example.com」 is enough. `null`: that is no address.
 */
export function pageOf(typed: string): string | null {
  const text = typed.trim()
  if (!text || /\s/.test(text)) return null
  const own = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|[^/]+\.local\b)/.test(text)
  try {
    const url = new URL(/^https?:\/\//i.test(text) ? text : `${own ? 'http' : 'https'}://${text}`)
    if (!url.hostname.includes('.') && url.hostname !== 'localhost' && !url.hostname.startsWith('[')) return null
    const base = url.pathname.replace(/\/settings\/sync\/?$/, '').replace(/\/$/, '')
    return `${url.origin}${base}/settings/sync`
  } catch {
    return null
  }
}
