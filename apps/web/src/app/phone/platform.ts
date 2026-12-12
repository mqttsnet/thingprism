import { onBeforeUnmount, ref, type Ref } from 'vue'

/**
 * Phones get their own shell (a tab bar and an iOS-style navigation bar instead of the side
 * navigation). Below this width the page is laid out for one hand.
 */
export const PHONE_QUERY = '(max-width: 760px)'

/** Whether the window is phone-sized now; follows rotation and resizing while the caller lives. */
export function usePhone(): Ref<boolean> {
  const media = globalThis.matchMedia?.(PHONE_QUERY)
  const phone = ref(media?.matches ?? false)
  const update = (event: MediaQueryListEvent) => (phone.value = event.matches)
  media?.addEventListener('change', update)
  onBeforeUnmount(() => media?.removeEventListener('change', update))
  return phone
}

/**
 * The ThingPrism mobile app (apps/mobile) shows this web UI in a web view whose user agent ends in
 * "ThingPrismApp". Android does not give remote pages the native bridge, so the user agent is how
 * the page knows.
 */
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
