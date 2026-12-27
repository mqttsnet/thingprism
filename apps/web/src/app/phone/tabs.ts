import type { NavPage } from '../navigation'

/** The phone's tab bar: the pages used every day; everything else is listed on 更多. */
export const TAB_PAGES: readonly string[] = ['overview', 'accounts', 'pools', 'instances']

export const MORE_ROUTE = 'more'

export interface PhoneTab {
  key: string
  label: string
  icon: string
}

export function phoneTabs(pages: readonly NavPage[]): PhoneTab[] {
  return [...pages.filter((page) => TAB_PAGES.includes(page.key)), { key: MORE_ROUTE, label: 'nav.more', icon: 'more' }]
}

/** Pages without a tab, listed on 更多 (the settings are listed there page by page). */
export function morePages(pages: readonly NavPage[]): NavPage[] {
  return pages.filter((page) => !TAB_PAGES.includes(page.key) && page.key !== 'settings')
}

/** The tab a page belongs to: its own, or 更多 for everything reached from there. */
export function tabOf(pageKey: string): string {
  return TAB_PAGES.includes(pageKey) ? pageKey : MORE_ROUTE
}

/** Whether a page is the top of its tab (no way back). */
export function isTabRoot(pageKey: string): boolean {
  return pageKey === MORE_ROUTE || TAB_PAGES.includes(pageKey)
}
