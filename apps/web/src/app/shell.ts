import type { Component } from 'vue'

/**
 * What features add to the frame around every page, from `src/features/<name>/shell.ts`:
 *
 * - `header`: small buttons at the right of the top bar (the bell);
 * - `banners`: notices above every page (announcements);
 * - `background`: components with no place of their own that live as long as the shell, such as a
 *   poller or a notice that can appear on any page;
 * - `footer`: a strip at the foot of the window, on computers (what the accounts at work have left);
 * - `general`: rows a feature adds to 设置 → 通用.
 *
 * Each component receives the current `workspaceId`. The shell does not change for a new one.
 */
export interface ShellPart {
  id: string
  order?: number
  component: Component
}

interface ShellModule {
  header?: ShellPart[]
  banners?: ShellPart[]
  background?: ShellPart[]
  footer?: ShellPart[]
  general?: ShellPart[]
}

const modules = Object.values(import.meta.glob<ShellModule>('../features/*/shell.ts', { eager: true }))

const byOrder = (a: ShellPart, b: ShellPart) => (a.order ?? 99) - (b.order ?? 99)

export const shellHeader = modules.flatMap((m) => m.header ?? []).sort(byOrder)
export const shellBanners = modules.flatMap((m) => m.banners ?? []).sort(byOrder)
export const shellFooter = modules.flatMap((m) => m.footer ?? []).sort(byOrder)
export const generalSettings = modules.flatMap((m) => m.general ?? []).sort(byOrder)
export const shellBackground = modules.flatMap((m) => m.background ?? []).sort(byOrder)
