import { describe, expect, it } from 'vitest'

/**
 * One card for the whole app: this is what keeps it so. A page that needs more adds a block, a slot or an
 * extension (see ./index.ts); one that is not pleased with how cards look changes ./card.css, for everybody.
 */
/** Called cards, and something else. */
const KNOWN = new Set([
  'app/auth/AuthLayout.vue', // the page around signing in
  'features/board/surface/BoardCard.vue', // the floating board: sizes and glass of its own, as the system's widgets have
  'features/devices/components/DeviceToolsSection.vue', // rows with their own controls in the drawer of a computer
])

const files = import.meta.glob<string>(['../../../{app,features,providers}/**/*.{vue,ts,css}', '!../../../**/*.test.ts'], { eager: true, query: '?raw', import: 'default' })
const name = (path: string) => path.replace(/^(\.\.\/)+/, '')
const styleOf = (code: string, path: string) => (path.endsWith('.css') ? code : [...code.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join('\n'))
const wrong = (is: (code: string, path: string) => boolean) => Object.entries(files).filter(([path, code]) => is(code, path)).map(([path]) => name(path))

describe('cards', () => {
  it('are imported from one place', () => {
    expect(wrong((code) => /from '[^']*shared\/ui\/card\//.test(code) || /import '[^']*card\.css'/.test(code))).toEqual([])
  })

  it('have their look from one place', () => {
    expect(wrong((code, path) => /\.tp-card|--tp-card-[a-z-]+\s*:/.test(styleOf(code, path)))).toEqual([])
  })

  it('are not drawn by a page itself', () => {
    const own = /(^|[\s,}])\.(?:[a-z]+-)?cards?\b[^{}]*\{[^}]*(border|box-shadow|background|grid-template)/
    expect(wrong((code, path) => own.test(styleOf(code, path)) && !KNOWN.has(name(path)))).toEqual([])
  })

  it('are what every list called so shows', () => {
    expect(wrong((code, path) => /Cards\.vue$/.test(path) && !/<CardGrid/.test(code))).toEqual([])
  })
})
