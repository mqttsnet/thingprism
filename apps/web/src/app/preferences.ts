import { defineStore } from 'pinia'
import { ref, watch, type Ref } from 'vue'

/** Choices about this screen, kept in this browser: they say nothing about the accounts themselves. */
export function stored<T extends string | boolean>(key: string, initial: T): Ref<T> {
  const name = `thingprism.${key}`
  let start = initial
  try {
    const saved = globalThis.localStorage?.getItem(name)
    if (saved !== null && saved !== undefined) start = JSON.parse(saved) as T
  } catch {
    // Unreadable or blocked storage: the default.
  }
  const value = ref(start) as Ref<T>
  watch(value, (next) => {
    try {
      globalThis.localStorage?.setItem(name, JSON.stringify(next))
    } catch {
      // The choice then lasts until the page is closed.
    }
  })
  return value
}

export const usePreferences = defineStore('preferences', () => ({
  /** E-mail addresses are masked in lists, for screenshots and shared screens. */
  hideEmails: stored<boolean>('hide-emails', true),
  accountsView: stored<'rows' | 'cards'>('accounts-view', 'cards'),
  accountsSort: stored<'default' | 'quota_desc' | 'reset_asc' | 'attention_first' | 'recent'>('accounts-sort', 'default'),
  proxiesView: stored<'cards' | 'rows'>('proxies-view', 'cards'),
  windowsView: stored<'cards' | 'rows'>('windows-view', 'cards'),
  gatewayView: stored<'cards' | 'rows'>('gateway-view', 'cards'),
  devicesView: stored<'cards' | 'rows'>('devices-view', 'cards'),
  toolkitView: stored<'cards' | 'rows'>('toolkit-view', 'cards'),
  overviewBy: stored<'pool' | 'account'>('overview-by', 'account'),
  /** Comma-separated metric IDs shown on Overview KPI strip and floating HUD. */
  overviewMetrics: stored<string>('overview-metrics', 'tokens,minute,requests,usable'),
  /** Off until somebody wants it (总览 → 调整): it lies over what a page shows. */
  floatingMetricsEnabled: stored<boolean>('floating-metrics-enabled', false),
  floatingMetricsCollapsed: stored<boolean>('floating-metrics-collapsed', false),
  floatingMetricsCorner: stored<'br' | 'bl' | 'tr' | 'tl'>('floating-metrics-corner', 'br'),
  floatingMetrics: stored<string>('floating-metrics', 'usable,pools,tokens'),
  /** The floating board and the tray icon (features/board/choices.ts), and where the board lies on a page. */
  board: stored<string>('board', ''),
  boardPlace: stored<string>('board-place', ''),
  /** Comma-separated pinned account and pool IDs shown at the top of lists. */
  pinnedAccounts: stored<string>('pinned-accounts', ''),
  pinnedPools: stored<string>('pinned-pools', ''),
  /** The terminal new windows open in; empty: the system's own. */
  terminal: stored<string>('terminal', ''),
  /** Ask for the fingerprint or system password before showing a one-time code (desktop app). */
  confirmIdentity: stored<boolean>('confirm-identity', true),
  /** Remembered browser OAuth sign-in destination and browser choice. */
  signInPlace: stored<'builtin' | 'system_browser'>('sign-in-place', 'builtin'),
  signInBrowser: stored<'default' | 'chrome' | 'safari' | 'edge' | 'firefox' | 'brave' | 'arc' | 'chromium'>('sign-in-browser', 'default'),
}))
