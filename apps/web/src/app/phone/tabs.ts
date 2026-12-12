import { IconUser } from '@tabler/icons-vue'
import type { Component } from 'vue'

import type { NavPage, NavTreeSection } from '../navigation'

/**
 * The phone's tab bar: the areas used every day get a tab, in navigation order; everything else
 * (AI tasks, accounts, review, settings) is listed on 我的. A section the member may not open has
 * no tab.
 */
export const TAB_SECTIONS: readonly string[] = ['home', 'content', 'library', 'publish']

/** Tab labels are short: five fit across a phone. */
const SHORT_LABELS: Record<string, string> = { library: '素材' }

export const ME_ROUTE = 'me'

export interface PhoneTab {
  key: string
  label: string
  icon: Component
  /** The pages the tab switches between (a segmented control when there are several). */
  pages: NavPage[]
}

export function phoneTabs(tree: NavTreeSection[]): PhoneTab[] {
  const tabs: PhoneTab[] = tree
    .filter((section) => TAB_SECTIONS.includes(section.key))
    .map((section) => ({
      key: section.key,
      label: SHORT_LABELS[section.key] ?? section.label,
      icon: section.icon,
      pages: section.pages,
    }))
  tabs.push({ key: ME_ROUTE, label: '我的', icon: IconUser, pages: [] })
  return tabs
}

/** Sections without a tab, listed on 我的. */
export function moreSections(tree: NavTreeSection[]): NavTreeSection[] {
  return tree.filter((section) => !TAB_SECTIONS.includes(section.key))
}

/** The tab a page belongs to: its section's, or 我的 for everything reached from there. */
export function tabOf(tabs: PhoneTab[], pageKey: string): string {
  return tabs.find((tab) => tab.pages.some((page) => page.key === pageKey))?.key ?? ME_ROUTE
}

/** Whether a page is the top of its tab (no back button). */
export function isTabRoot(tabs: PhoneTab[], pageKey: string): boolean {
  return pageKey === ME_ROUTE || tabs.some((tab) => tab.pages.some((page) => page.key === pageKey))
}
