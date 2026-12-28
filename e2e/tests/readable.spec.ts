import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'

import { DATABASE, expect, open, test } from './support'

/** axe-core looks at every page as a screen reader and somebody with weak eyes would. */
const axe = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf8')
const PAGES = ['overview', 'accounts', 'pools', 'proxies', 'work', 'chat', 'usage', 'gateway', 'toolkit', 'notifications', 'settings/general', 'settings/appearance', 'settings/notifications', 'settings/privacy', 'settings/security', 'settings/devices', 'settings/team', 'settings/logs', 'settings/about']
const RULES = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']

interface Finding {
  id: string
  impact: string
  nodes: { html: string }[]
}

// The pages are the same with either database: once is enough.
test.skip(DATABASE !== 'sqlite', 'looked at with SQLite')

for (const [locale, colorScheme] of [
  ['zh-CN', 'light'],
  ['en-US', 'dark'],
] as const) {
  test.describe(`${locale}, ${colorScheme}`, () => {
    test.use({ locale, colorScheme })

    test('every page can be read, by eye and by a screen reader', async ({ page, owner }) => {
      test.setTimeout(150_000)
      const found: string[] = []
      for (const path of PAGES) {
        await open(page, owner, path)
        await expect(page.getByRole('heading', { level: 1 }).first()).toBeAttached()
        await page.waitForTimeout(400) // what is loaded, and what fades in
        await page.evaluate(axe)
        const serious = await page.evaluate(async (values) => {
          const { violations } = await (globalThis as unknown as { axe: { run: (what: Document, how: object) => Promise<{ violations: Finding[] }> } }).axe.run(document, { resultTypes: ['violations'], runOnly: { type: 'tag', values } })
          return violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${v.id}: ${v.nodes[0]!.html.slice(0, 160)}`)
        }, RULES)
        found.push(...serious.map((one) => `${path}: ${one}`))
      }
      expect(found).toEqual([])
    })
  })
}
