import type { Component } from 'vue'

/**
 * What features add to the workspace shell itself, from `src/features/<name>/shell.ts`:
 *
 * - `header`: small widgets at the right of the top bar, before the appearance switch (the bell);
 * - `banners`: notices above every page (announcement banners);
 * - `background`: components with no place of their own that live as long as the shell, such as a
 *   poller or a dialog that can open on any page.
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
}

const modules = Object.values(import.meta.glob<ShellModule>('../features/*/shell.ts', { eager: true }))

const byOrder = (a: ShellPart, b: ShellPart) => (a.order ?? 99) - (b.order ?? 99)

export const shellHeader = modules.flatMap((m) => m.header ?? []).sort(byOrder)
export const shellBanners = modules.flatMap((m) => m.banners ?? []).sort(byOrder)
export const shellBackground = modules.flatMap((m) => m.background ?? []).sort(byOrder)
