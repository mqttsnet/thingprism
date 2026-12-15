import { onBeforeUnmount, ref, type Ref } from 'vue'

/**
 * The phone app (apps/phone) is served at /m/. Phones get it instead of this web app: a window
 * narrower than PHONE_QUERY is sent there, unless the reader chose the computer pages (电脑版页面 in
 * the phone app's 我的, which opens a page with ?desktop=1 and is remembered in this browser).
 *
 * The ThingPrism mobile app (apps/mobile) is a web view whose user agent ends in "ThingPrismApp";
 * Android does not give remote pages the native bridge, so the user agent is how a page knows.
 */
export const PHONE_QUERY = '(max-width: 760px)'
export const PHONE_BASE = '/m/'
export const DESKTOP_SITE_KEY = 'thingprism.desktopSite'

/** Whether the window is phone-sized now; follows rotation and resizing while the caller lives. */
export function usePhone(): Ref<boolean> {
  const media = globalThis.matchMedia?.(PHONE_QUERY)
  const phone = ref(media?.matches ?? false)
  const update = (event: MediaQueryListEvent) => (phone.value = event.matches)
  media?.addEventListener('change', update)
  onBeforeUnmount(() => media?.removeEventListener('change', update))
  return phone
}

export function appPlatform(userAgent = globalThis.navigator?.userAgent ?? ''): 'ios' | 'android' | null {
  if (!/\bThingPrismApp\b/.test(userAgent)) return null
  return /Android/i.test(userAgent) ? 'android' : 'ios'
}

export const IN_APP = appPlatform() !== null

/** The app's own page for choosing another server, served from inside the app. */
export function switchServerUrl(platform = appPlatform()): string | null {
  if (platform === 'ios') return 'capacitor://localhost/index.html?switch=1'
  if (platform === 'android') return 'https://localhost/index.html?switch=1'
  return null
}

function storage(): Storage | undefined {
  try {
    return globalThis.localStorage
  } catch {
    return undefined
  }
}

/** The reader asked for the computer pages on this phone (or left them again). */
export function setDesktopSite(on: boolean): void {
  if (on) storage()?.setItem(DESKTOP_SITE_KEY, '1')
  else storage()?.removeItem(DESKTOP_SITE_KEY)
}

export function wantsDesktopSite(): boolean {
  return storage()?.getItem(DESKTOP_SITE_KEY) === '1'
}

/**
 * Where a page of this web app is in the phone app: the phone app's path (below /m/) with the
 * workspace as `?w=`, or null for a page that is only on the computer. Notification and AI links
 * are web paths; the phone app follows them through this too.
 */
export function phonePath(webPath: string): string | null {
  const url = new URL(webPath, 'http://x')
  const query = url.searchParams
  if (url.pathname === '/login') return '/login'
  if (url.pathname === '/' || url.pathname === '') return '/'
  const match = /^\/w\/([^/]+)\/?(.*)$/.exec(url.pathname)
  if (!match) return null
  const workspace = match[1] === '-' ? null : match[1]!
  const rest = match[2]!.replace(/\/$/, '')
  const at = (path: string) => (workspace ? `${path}${path.includes('?') ? '&' : '?'}w=${workspace}` : path)
  let found: RegExpExecArray | null
  if (rest === '') return at('/')
  if (rest === 'publish') return at(query.get('job') ? `/jobs/${query.get('job')}` : '/jobs')
  if (rest === 'accounts') return at(query.get('account') ? `/accounts/${query.get('account')}` : '/accounts')
  if ((found = /^works\/([^/]+)(\/.*)?$/.exec(rest))) return at(`/works/${found[1]}`)
  if (rest === 'works') return at('/works')
  if ((found = /^agent\/([^/]+)$/.exec(rest)) && found[1] !== 'schedules') return at(`/agent/${found[1]}`)
  if (rest === 'agent') return at('/agent')
  if (rest === 'notifications') return at('/notifications')
  if (rest === 'insights') return at('/insights')
  const settings: Record<string, string> = {
    'settings/security': '/me/security',
    'settings/sign-in': '/me',
    'settings/appearance': '/me',
    'settings/notifications': '/me/notifications',
    'settings/phone': '/me/phone',
    'settings/about': '/me',
  }
  return settings[rest] ? at(settings[rest]) : null
}

/** The phone app's address for a page of this web app: the same page there, else its home. */
export function phoneUrl(webPath: string): string {
  const path = phonePath(webPath)
  if (path) return `${PHONE_BASE}${path.replace(/^\//, '')}`
  const workspace = /^\/w\/([^/-][^/]*)/.exec(webPath)?.[1]
  return workspace ? `${PHONE_BASE}?w=${workspace}` : PHONE_BASE
}

/** Pages a phone opens here, not in the phone app: first-run setup, sign-up and invitation links. */
const WEB_ONLY = new Set(['setup', 'register', 'invite'])

/** Whether this navigation should go to the phone app instead. */
export function goesToPhoneApp(
  to: { name?: unknown; meta: { open?: boolean }; query: Record<string, unknown> },
  phone = globalThis.matchMedia?.(PHONE_QUERY).matches ?? false,
): boolean {
  if (to.query.desktop === '1') setDesktopSite(true)
  if (!phone || wantsDesktopSite()) return false
  return !to.meta.open && !WEB_ONLY.has(String(to.name ?? ''))
}
