/**
 * The desktop app opens /setup#setup_token=… so that nobody on their own computer has to look the token up.
 * It leaves the address at once, before the router sees it: from there it would get into the history
 * again, or into `?redirect=…` of the sign-in page and with that to the server.
 */
let token = ''

export function takeSetupToken(place: Pick<Location, 'hash' | 'pathname' | 'search'> = window.location, history: Pick<History, 'state' | 'replaceState'> = window.history): void {
  const found = new URLSearchParams(place.hash.slice(1)).get('setup_token')
  if (!found) return
  token = found
  history.replaceState(history.state, '', place.pathname + place.search)
}

export const setupToken = () => token
